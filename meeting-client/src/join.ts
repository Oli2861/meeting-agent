import { mediaLayer } from "./media-layer.ts"
import { chromium } from "playwright"
import { TeamsManager } from "./teams-adapter.ts"
const url = process.argv[2]
const stayMs = Number(process.argv[3] ?? 15) * 1000
const name = process.env.BOT_NAME ?? "Meeting Bot"

if (!url) {
    console.error('Usage: node src/join.ts "<meeting-url>" [seconds-in-call]')
    process.exit(2)
}

const browser = await chromium.launch({
    headless: false,
    args: [
        "--use-fake-ui-for-media-stream",
        "--use-fake-device-for-media-stream",
        "--autoplay-policy=no-user-gesture-required",
    ],
})
// bypassCSP: Teams' script-src blocks the blob: URL media-layer.ts loads its worklet from
const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, bypassCSP: true })
import { WsClient } from "./WsClient.ts"
import { readWav16k, writeWav } from "./utilities/audioUtilities.ts"


const wsClient = new WsClient()
const teams = new TeamsManager(
    page,
    [wsClient],
    { screenshotDir: "out/screens" }
)
wsClient.addListener(teams)



let success = false
try {

    // Register MyRTCPeerConnection & forward only its logs
    await page.addInitScript(mediaLayer)
    page.on("console", (msg) => {
        const text = msg.text()
        if (text.startsWith("layer:") || text.startsWith("page:")) console.log(`[page] ${text}`)
    })
    await page.exposeFunction("onPcm", (start: number, samples: number[]) => teams.onPcm(start, samples))
    await page.exposeFunction("onSpeakers", (names: string[]) => teams.onSpeakers(names))

    await wsClient.waitForConnection()
    await teams.join(url, name)
    await teams.awaitAdmission()
    await teams.startSpeakerTracking({ debug: process.env.SPEAKER_DEBUG === "1" })
    await teams.unmute()
    await page.waitForTimeout(3000)
    // await teams.handleAudioFrame(readWav16k("hello.wav"))
    console.log(`[teams] in call, staying ${stayMs / 1000}s`)
    await page.waitForTimeout(stayMs)
    await teams.leave()
    success = true
} catch (e) {
    console.error(`[teams] failed: ${e instanceof Error ? e.message : e}`)
    await teams.snap("error").catch(() => { })
} finally {
    writeWav("out/meeting.wav", teams.chunks)
    if (teams.replyChunks.length) writeWav("out/bot-reply.wav", teams.replyChunks)
    await browser.close()
}

console.log(success ? "PASS" : "FAIL")
process.exit(success ? 0 : 1)
