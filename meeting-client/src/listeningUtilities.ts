import fs from "node:fs"
import type { Page } from "playwright"
import { mediaLayer } from "./media-layer.ts"

export async function registerTeamsListeningUtilities(page: Page) {
    // Register MyRTCPeerConnection & forward only its logs
    await page.addInitScript(mediaLayer)
    page.on("console", (msg) => {
        const text = msg.text()
        if (text.startsWith("layer:") || text.startsWith("page:")) console.log(`[page] ${text}`)
    })
    await page.exposeFunction("onPcm", onPcm)
}

const SAMPLE_RATE = 16000
// used to collect data for WAV file (44-byte header + samples)
const chunks: { start: number, pcm: Int16Array }[] = []
let lastStart: number | null = null
function onPcm(start: number, samples: number[]) {
    // JSON array -> 16bit audio in an int array
    const pcm = Int16Array.from(samples)
    if (lastStart !== null && start !== lastStart + pcm.length) {
        console.log(`[audio] gap: expected ${lastStart + pcm.length}, got ${start}`)
    }
    lastStart = start
    chunks.push({ start, pcm })
    if (chunks.length % 10 === 0) {
        const seconds = chunks.reduce((sum, c) => sum + c.pcm.length, 0) / SAMPLE_RATE
        console.log(`[audio] ${chunks.length} chunks, ${seconds.toFixed(1)} s`)
    }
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
export function writeWav(path: string, sampleRate = 16000) {
    if (!chunks.length) {
        console.warn("No chunks found")
        return
    }
    const totalSamples = chunks.reduce((sum, c) => sum + c.pcm.length, 0)
    const dataBytes = totalSamples * 2               // 2 bytes per 16-bit sample
    const buf = Buffer.alloc(44 + dataBytes)

    // RIFF header
    buf.write("RIFF", 0)
    buf.writeUInt32LE(36 + dataBytes, 4)             // file size - 8
    buf.write("WAVE", 8)

    // fmt chunk: describes the audio format
    buf.write("fmt ", 12)
    buf.writeUInt32LE(16, 16)                        // fmt chunk size
    buf.writeUInt16LE(1, 20)                         // 1 = PCM
    buf.writeUInt16LE(1, 22)                         // channels: mono
    buf.writeUInt32LE(sampleRate, 24)
    buf.writeUInt32LE(sampleRate * 2, 28)            // byte rate
    buf.writeUInt16LE(2, 32)                         // block align
    buf.writeUInt16LE(16, 34)                        // bits per sample

    // data chunk: the samples themselves
    buf.write("data", 36)
    buf.writeUInt32LE(dataBytes, 40)

    let offset = 44
    for (const { pcm } of chunks) {
        for (const sample of pcm) {
            buf.writeInt16LE(sample, offset)
            offset += 2
        }
    }

    fs.writeFileSync(path, buf)
    console.log(`[audio] wrote ${path}: ${(totalSamples / sampleRate).toFixed(1)} s`)
}
