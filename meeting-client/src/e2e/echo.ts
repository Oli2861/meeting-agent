// E2E: a second guest ("Test Person") speaks hello.wav and must hear it back through the bot's echo.
//
//   MEETING_URL="<meeting-url>" npm run test:e2e
//
// Both guests wait in the lobby: admit "Echo Bot" and "Test Person" from the meeting.
import type { ChildProcess } from "node:child_process"
import { chromium, type Browser } from "playwright"
import { mediaLayer } from "../media-layer.ts"
import { TeamsManager } from "../teams-adapter.ts"
import { speakSamples } from "../speak.ts"
import { readWav16k, writeWav } from "../utilities/audioUtilities.ts"
import { SAMPLE_RATE, heardItself, sleep, start, startBackend, stop, waitForPort } from "./harness.ts"

const url = process.env.MEETING_URL
if (!url) {
    console.error('Usage: MEETING_URL="<meeting-url>" npm run test:e2e')
    process.exit(2)
}

let backend: ChildProcess | undefined
let bot: ChildProcess | undefined
let browser: Browser | undefined
let success = false
const heard: { start: number, pcm: Int16Array }[] = []
const recorded = () => Int16Array.from(heard.flatMap((c) => Array.from(c.pcm)))

try {
    backend = startBackend()
    await waitForPort(8080)

    let botReady!: () => void
    const botInCall = new Promise<void>((r) => { botReady = r })
    process.env.BOT_NAME = "Echo Bot"
    bot = start("bot", "node", ["src/join.ts", url, "600"], ".", (line) => {
        if (line.includes("in call, staying")) botReady()
    })
    bot.once("exit", (code) => console.log(`[bot] exited with ${code}`))

    browser = await chromium.launch({
        headless: false,
        args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"],
    })
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, bypassCSP: true })
    await page.addInitScript(mediaLayer)
    await page.exposeFunction("onPcm", (start: number, samples: number[]) => {
        heard.push({ start, pcm: Int16Array.from(samples) })
    })

    const person = new TeamsManager(page, [], { screenshotDir: "out/screens-person" })
    console.log('[test] admit "Echo Bot" and "Test Person" from the meeting lobby')
    await person.join(url, "Test Person")
    await person.awaitAdmission()
    await person.unmute()
    await botInCall

    // Let the bot's own hello.wav finish, then take a silent baseline
    await sleep(6000)
    const baselineFrom = recorded().length
    await sleep(2000)
    const speakFrom = recorded().length

    const hello = readWav16k("hello.wav")
    console.log("[test] person speaks hello.wav")
    await speakSamples(page, hello)
    await sleep(hello.length / SAMPLE_RATE * 1000 + 6000)

    const all = recorded()
    success = heardItself(hello, all.subarray(baselineFrom, speakFrom), all.subarray(speakFrom))
} catch (e) {
    console.error(`[test] failed: ${e instanceof Error ? e.message : e}`)
} finally {
    writeWav("out/person.wav", heard)
    await browser?.close()
    stop(bot)
    stop(backend)
}

console.log(success ? "PASS" : "FAIL")
process.exit(success ? 0 : 1)
