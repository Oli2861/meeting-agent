import fs from "node:fs"
export interface PcmChunk {
    start: number
    pcm: Int16Array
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
// Writes 16 kHz, 16-bit, mono PCM chunks as a WAV file
export function writeWav(path: string, chunks: PcmChunk[], sampleRate = 16000) {
    if (!chunks.length) {
        console.warn("No chunks found");
        return;
    }

    // Sort chunks chronologically
    const sorted = [...chunks].sort((a, b) => a.start - b.start);

    // Compute total samples based on the end of the last chunk
    const lastChunk = sorted[sorted.length - 1];
    const totalSamples = Math.round(lastChunk.start * sampleRate) + lastChunk.pcm.length;
    const dataBytes = totalSamples * 2;
    const totalLength = 44 + dataBytes;

    // Buffer.alloc zeroes the memory automatically, handling silence padding
    const buf = Buffer.alloc(totalLength);

    // RIFF Chunk Descriptor
    buf.write("RIFF", 0);
    buf.writeUInt32LE(36 + dataBytes, 4);
    buf.write("WAVE", 8);

    // "fmt " Sub-chunk
    buf.write("fmt ", 12);
    buf.writeUInt32LE(16, 16);               // Subchunk1Size (16 for PCM)
    buf.writeUInt16LE(1, 20);                // AudioFormat (1 = PCM)
    buf.writeUInt16LE(1, 22);                // NumChannels (1 = Mono)
    buf.writeUInt32LE(sampleRate, 24);       // SampleRate
    buf.writeUInt32LE(sampleRate * 2, 28);   // ByteRate (SampleRate * Channels * BitsPerSample / 8)
    buf.writeUInt16LE(2, 32);                // BlockAlign (Channels * BitsPerSample / 8)
    buf.writeUInt16LE(16, 34);               // BitsPerSample

    // "data" Sub-chunk
    buf.write("data", 36);
    buf.writeUInt32LE(dataBytes, 40);

    // Copy samples at their respective sample offsets
    for (const { start, pcm } of sorted) {
        const sampleOffset = Math.round(start * sampleRate);
        const byteOffset = 44 + sampleOffset * 2;

        // Fast memory copy instead of iterating per sample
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
/**
 * Encodes an Int16Array of PCM samples into a WAV Buffer.
 * 
 * @param {Int16Array} samples - Raw 16-bit PCM samples (interleaved if stereo)
 * @param {number} sampleRate - e.g. 44100, 48000, 16000
 * @param {number} numChannels - 1 for mono, 2 for stereo
 * @returns {Buffer} - Complete WAV file buffer
 */
export function pcm16ToWav(
    samples: Int16Array,
    sampleRate = 44100,
    numChannels = 1
): Buffer {
    const bytesPerSample = 2;
    const blockAlign = numChannels * bytesPerSample;
    const byteRate = sampleRate * blockAlign;
    const dataByteLength = samples.byteLength;

    const header = Buffer.alloc(44);

    // RIFF Header
    header.write("RIFF", 0);
    header.writeUInt32LE(36 + dataByteLength, 4);
    header.write("WAVE", 8);

    // fmt Sub-chunk
    header.write("fmt ", 12);
    header.writeUInt32LE(16, 16);
    header.writeUInt16LE(1, 20);
    header.writeUInt16LE(numChannels, 22);
    header.writeUInt32LE(sampleRate, 24);
    header.writeUInt32LE(byteRate, 28);
    header.writeUInt16LE(blockAlign, 32);
    header.writeUInt16LE(16, 34);

    // data Sub-chunk
    header.write("data", 36);
    header.writeUInt32LE(dataByteLength, 40);

    // Direct zero-copy / buffer slice from the typed array
    const pcmBuffer = Buffer.from(
        samples.buffer,
        samples.byteOffset,
        samples.byteLength
    );

    return Buffer.concat([header, pcmBuffer]);
}
