import fs from "node:fs";

export interface PcmChunk {
    /** Start time in seconds (e.g. 0.0, 1.25) */
    start: number;
    pcm: Int16Array;
}
/*

| Bytes | Field           | Your value             |
| ----- | --------------- | ---------------------- |
| 0–3   | `"RIFF"`        | text                   |
| 4–7   | File size − 8   | 36 + data bytes        |
| 8–11  | `"WAVE"`        | text                   |
| 12–15 | `"fmt "`        | text (note the space)  |
| 16–19 | fmt chunk size  | 16                     |
| 20–21 | Audio format    | 1 (PCM)                |
| 22–23 | Channels        | 1                      |
| 24–27 | Sample rate     | 16000                  |
| 28–31 | Byte rate       | 32000 (rate × 2 bytes) |
| 32–33 | Block align     | 2                      |
| 34–35 | Bits per sample | 16                     |
| 36–39 | `"data"`        | text                   |
| 40–43 | Data size       | samples × 2            |
*/

/**
 * Creates a standard 44-byte WAV header buffer for linear 16-bit PCM audio.
 *
 * @param dataByteLength Total byte length of the PCM sample payload
 * @param sampleRate Sampling rate in Hz (e.g. 16000, 44100, 48000)
 * @param numChannels Number of channels (1 = mono, 2 = stereo)
 * @returns 44-byte WAV header Buffer
 */
export function createWavHeader(
    dataByteLength: number,
    sampleRate = 16000,
    numChannels = 1
): Buffer {
    const bytesPerSample = 2; // 16-bit PCM = 2 bytes
    const blockAlign = numChannels * bytesPerSample;
    const byteRate = sampleRate * blockAlign;
    const header = Buffer.alloc(44);

    // --- RIFF Chunk Descriptor ---
    header.write("RIFF", 0);
    header.writeUInt32LE(36 + dataByteLength, 4); // ChunkSize (total size - 8)
    header.write("WAVE", 8);

    // --- "fmt " Sub-chunk ---
    header.write("fmt ", 12);
    header.writeUInt32LE(16, 16);                 // Subchunk1Size (16 for PCM)
    header.writeUInt16LE(1, 20);                  // AudioFormat (1 = Linear PCM)
    header.writeUInt16LE(numChannels, 22);        // NumChannels
    header.writeUInt32LE(sampleRate, 24);         // SampleRate
    header.writeUInt32LE(byteRate, 28);           // ByteRate
    header.writeUInt16LE(blockAlign, 32);         // BlockAlign
    header.writeUInt16LE(16, 34);                 // BitsPerSample

    // --- "data" Sub-chunk ---
    header.write("data", 36);
    header.writeUInt32LE(dataByteLength, 40);     // Subchunk2Size

    return header;
}

/**
 * Encodes a single contiguous Int16Array of PCM samples into a complete WAV Buffer.
 * Uses fast zero-copy memory slicing instead of per-sample loop writes.
 *
 * @param samples Raw 16-bit PCM samples (interleaved if stereo)
 * @param sampleRate Sampling rate in Hz (default: 16000)
 * @param numChannels Number of channels (default: 1)
 * @returns Complete WAV Buffer ready for disk write or network transmission
 */
export function pcm16ToWav(
    samples: Int16Array,
    sampleRate = 16000,
    numChannels = 1
): Buffer {
    const header = createWavHeader(samples.byteLength, sampleRate, numChannels);
    const pcmBuffer = Buffer.from(
        samples.buffer,
        samples.byteOffset,
        samples.byteLength
    );

    return Buffer.concat([header, pcmBuffer]);
}

/**
 * Writes an array of timestamped 16-bit mono PCM chunks into a WAV file.
 * Handles chronological sorting and automatically inserts zero-padded silence for timeline gaps.
 *
 * @param path Destination file path
 * @param chunks Array of PcmChunk objects containing start times (seconds) and sample data
 * @param sampleRate Sampling rate in Hz (default: 16000)
 */
export function writeWav(path: string, chunks: PcmChunk[], sampleRate = 16000): void {
    if (!chunks.length) {
        console.warn("No chunks found");
        return;
    }
    // Ensure chunks are placed in chronological order
    const sorted = [...chunks].sort((a, b) => a.start - b.start);

    // Compute total samples based on the endpoint of the final chunk
    const lastChunk = sorted[sorted.length - 1];
    const totalSamples = lastChunk.start + lastChunk.pcm.length;
    const dataBytes = totalSamples * 2;
    const totalLength = 44 + dataBytes;

    // Buffer.alloc fills with 0x00, naturally generating silence in gaps
    const buf = Buffer.alloc(totalLength);

    // Write the standard 44-byte WAV header at the beginning
    const header = createWavHeader(dataBytes, sampleRate, 1);
    header.copy(buf, 0);

    // Blit PCM chunks into their target sample positions
    for (const { start, pcm } of sorted) {
        const sampleOffset = start;
        const byteOffset = 44 + sampleOffset * 2;

        const chunkBuffer = Buffer.from(
            pcm.buffer,
            pcm.byteOffset,
            pcm.byteLength
        );
        chunkBuffer.copy(buf, byteOffset);
    }

    fs.writeFileSync(path, buf);

    console.log(`[audio] wrote ${path}: ${(totalSamples / sampleRate).toFixed(1)} s`);
}
// Reads a WAV file and returns its samples as an Int16Array.
// Requires 16 kHz, 16-bit, mono PCM (the format the bot uses everywhere).
export function readWav16k(path: string): Int16Array {
    const buf = fs.readFileSync(path)
    if (buf.toString("ascii", 0, 4) !== "RIFF" || buf.toString("ascii", 8, 12) !== "WAVE") {
        throw new Error(`${path} is not a WAV file`)
    }

    // Walk the chunks: some tools add extra chunks before "data", so don't assume 44 bytes
    let offset = 12
    let fmt = null
    while (offset + 8 <= buf.length) {
        const id = buf.toString("ascii", offset, offset + 4)
        const size = buf.readUInt32LE(offset + 4)
        const body = offset + 8

        if (id === "fmt ") {
            fmt = {
                format: buf.readUInt16LE(body),
                channels: buf.readUInt16LE(body + 2),
                sampleRate: buf.readUInt32LE(body + 4),
                bits: buf.readUInt16LE(body + 14),
            }
        }
        if (id === "data") {
            if (!fmt || fmt.format !== 1 || fmt.channels !== 1 || fmt.sampleRate !== 16000 || fmt.bits !== 16) {
                throw new Error(`${path} must be 16 kHz, 16-bit, mono PCM (got ${JSON.stringify(fmt)})`)
            }
            const samples = new Int16Array(size / 2)
            for (let i = 0; i < samples.length; i++) samples[i] = buf.readInt16LE(body + i * 2)
            return samples
        }
        offset = body + size + (size % 2) // chunks are padded to even sizes
    }
    throw new Error(`${path} has no data chunk`)
}


export function toFrame(buf: ArrayBuffer): Int16Array {
    return new Int16Array(buf, 0, buf.byteLength >> 1)
}
