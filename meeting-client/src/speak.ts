import fs from "node:fs"
import type { Page } from "playwright"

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

// Sends samples to the page in 1-second chunks; the player worklet queues and plays them.
export async function speakSamples(page: Page, samples: Int16Array, chunkSize = 16000) {
    for (let i = 0; i < samples.length; i += chunkSize) {
        const chunk = Array.from(samples.subarray(i, i + chunkSize))
        await page.evaluate((s) => window.__botSpeak(s), chunk)
    }
    console.log(`[speak] queued ${(samples.length / 16000).toFixed(1)} s`)
}

export async function speakWav(page: Page, path: string) {
    await speakSamples(page, readWav16k(path))
}
