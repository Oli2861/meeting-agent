// Echo test without Teams: a "bot" page and a "person" page talk over WebRTC on localhost.
// The bot page runs the real TeamsManager + WsClient against the real backend, so the person
// must hear its own hello.wav come back.
//
//   npm run test:loopback
import type { ChildProcess } from "node:child_process"
import { chromium, type Browser, type Page } from "playwright"
import { mediaLayer } from "../media-layer.ts"
import { TeamsManager } from "../teams-adapter.ts"
import { WsClient } from "../WsClient.ts"
import { speakSamples } from "../speak.ts"
import { readWav16k, writeWav } from "../utilities/audioUtilities.ts"
import { SAMPLE_RATE, heardItself, sleep, startBackend, stop, waitForPort } from "./harness.ts"

const PAGE_URL = "http://localhost:4567/"

async function openPeer(browser: Browser, onPcm: (start: number, samples: number[]) => unknown) {
    const page = await browser.newPage()
    await page.route(PAGE_URL, (r) => r.fulfill({ contentType: "text/html", body: "<!doctype html><title>peer</title>" }))
    await page.addInitScript(mediaLayer)
    await page.exposeFunction("onPcm", onPcm)
    page.on("console", (msg) => console.log(`[page] ${msg.text()}`))
    await page.goto(PAGE_URL)
    await page.evaluate(async () => {
        const pc = new RTCPeerConnection()
        const mic = await navigator.mediaDevices.getUserMedia({ audio: true })
        mic.getTracks().forEach((t) => pc.addTrack(t, mic))
        // Chrome only feeds remote WebRTC audio into Web Audio while a media element plays it
        pc.addEventListener("track", (e) => {
            const el = new Audio()
            el.srcObject = new MediaStream([e.track])
            el.muted = true
            void el.play()
        })
        ;(window as any).pc = pc
    })
    return page
}

// Non-trickle signaling: each side waits for ICE gathering, then hands over its full description
async function connect(offerer: Page, answerer: Page) {
    const gather = async (pc: RTCPeerConnection) => {
        if (pc.iceGatheringState !== "complete")
            await new Promise<void>((r) => pc.addEventListener("icegatheringstatechange", () => {
                if (pc.iceGatheringState === "complete") r()
            }))
        return pc.localDescription!.toJSON()
    }
    const offer = await offerer.evaluate(async (g) => {
        const pc: RTCPeerConnection = (window as any).pc
        await pc.setLocalDescription(await pc.createOffer())
        return new Function(`return (${g})`)()(pc)
    }, gather.toString())
    const answer = await answerer.evaluate(async ([g, o]) => {
        const pc: RTCPeerConnection = (window as any).pc
        await pc.setRemoteDescription(o)
        await pc.setLocalDescription(await pc.createAnswer())
        return new Function(`return (${g})`)()(pc)
    }, [gather.toString(), offer] as const)
    await offerer.evaluate((a) => (window as any).pc.setRemoteDescription(a), answer)
}

let backend: ChildProcess | undefined
let browser: Browser | undefined
let success = false
const heard: { start: number, pcm: Int16Array }[] = []
const recorded = () => Int16Array.from(heard.flatMap((c) => Array.from(c.pcm)))

try {
    backend = startBackend()
    await waitForPort(8080)

    browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required"] })

    const wsClient = new WsClient()
    let bot!: TeamsManager
    const botPage = await openPeer(browser, (start, samples) => bot.onPcm(start, samples))
    bot = new TeamsManager(botPage, [wsClient], { screenshotDir: "out/screens-loopback" })
    wsClient.addListener(bot)
    await wsClient.waitForConnection()

    const personPage = await openPeer(browser, (start, samples) => {
        heard.push({ start, pcm: Int16Array.from(samples) })
    })
    await connect(botPage, personPage)

    // Wait until audio flows both ways, then take a silent baseline
    const deadline = Date.now() + 15_000
    while (bot.chunks.length < 10 || heard.length < 10) {
        if (Date.now() > deadline) throw new Error(`no audio: bot got ${bot.chunks.length} chunks, person ${heard.length}`)
        await sleep(100)
    }
    const baselineFrom = recorded().length
    await sleep(1500)
    const speakFrom = recorded().length

    const hello = readWav16k("hello.wav")
    console.log("[test] person speaks hello.wav")
    await speakSamples(personPage, hello)
    await sleep(hello.length / SAMPLE_RATE * 1000 + 3000)

    const all = recorded()
    success = heardItself(hello, all.subarray(baselineFrom, speakFrom), all.subarray(speakFrom))
} catch (e) {
    console.error(`[test] failed: ${e instanceof Error ? e.message : e}`)
} finally {
    writeWav("out/loopback-person.wav", heard)
    await browser?.close()
    stop(backend)
}

console.log(success ? "PASS" : "FAIL")
process.exit(success ? 0 : 1)
