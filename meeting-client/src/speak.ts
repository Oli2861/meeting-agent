import type { Page } from "playwright"
import { readWav16k } from "./utilities/audioUtilities.ts"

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
