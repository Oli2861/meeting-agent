import fs from "node:fs"
import type { Page } from "playwright"
import { speakerSelectors, teams } from "./selectors.ts"
import { domChangeLogger, speakerObserver } from "./speaker-observer.ts"
import type { BotListener } from "./BotListener.ts"
import type { TeamsEventListener } from "./TeamsEventListener.ts"
import { speakSamples } from "./speak.ts"

interface TeamsAdapterConfig {
    screenshotDir: string
}

const SAMPLE_RATE = 16000
class TeamsAdapter {
    page: Page
    screenshotDir: string
    step: number
    observers: TeamsEventListener[]

    constructor(page: Page, observers: TeamsEventListener[], config: TeamsAdapterConfig) {
        this.page = page
        this.step = 0
        this.observers = observers
        this.screenshotDir = config.screenshotDir
        fs.mkdirSync(config.screenshotDir, { recursive: true })
    }

    // Numbered screenshot per state, so a failed run shows where it got stuck
    async snap(label: string) {
        this.step++
        const file = `${this.screenshotDir}/${String(this.step).padStart(2, "0")}-${label}.png`
        await this.page.screenshot({ path: file })
        console.log(`[teams] ${label} (${file})`)
    }

    // The launcher tries to open the desktop app (msteams:// link) when msLaunch=true,
    // which makes Chrome show a native "Open Microsoft Teams?" dialog that Playwright
    // can't click. Turning that off keeps everything inside the page.
    // /meet/<id> links redirect to the launcher; the web app URL it wraps skips it entirely.
    static browserOnlyUrl(url: string) {
        const u = new URL(url)
        if (u.pathname.startsWith("/meet/")) {
            u.searchParams.set("anon", "true")
            return `${u.origin}/_#${u.pathname}${u.search}`
        }
        if (u.pathname.includes("/dl/launcher/")) {
            u.searchParams.set("msLaunch", "false")
            u.searchParams.set("suppressPrompt", "true")
        }
        return u.toString()
    }

    async join(url: string, name: string) {
        this.botName = name
        const page = this.page
        await page.goto(TeamsManager.browserOnlyUrl(url))
        await this.snap("launcher")

        // Launcher only appears for links not rewritten above
        const nameInput = teams.nameInput(page)
        const launcher = teams.joinFromBrowser(page)
        await nameInput.or(launcher).waitFor({ timeout: 30_000 })
        if (await launcher.isVisible()) await launcher.click()
        await nameInput.waitFor({ timeout: 30_000 })
        await nameInput.fill(name)

        // Best effort: turn the camera off if Teams shows it on. Skipped if the switch isn't found.
        const camera = teams.cameraToggle(page)
        await camera.waitFor({ timeout: 10_000 }).catch(() => { })
        if (await camera.isVisible() && await camera.isChecked()) await camera.click()
        await this.snap("pre-join")

        await teams.joinNow(page).click()
        await Promise.all(this.observers.map((o) => o.onJoin()))
    }

    // Resolves "in-call" once admitted. Logs the lobby state while waiting.
    async awaitAdmission({ timeoutMs = 5 * 60_000 } = {}) {
        const page = this.page
        const inCall = teams.leaveButton(page)
        const lobby = teams.lobbyMessage(page)

        // Whichever shows up first: lobby or in call
        const first = await Promise.race([
            inCall.waitFor({ timeout: 60_000 }).then(() => "in-call"),
            lobby.waitFor({ timeout: 60_000 }).then(() => "lobby"),
        ])

        if (first === "lobby") {
            await this.snap("lobby")
            console.log("[teams] waiting in lobby, admit the bot from the meeting")
            await inCall.waitFor({ timeout: timeoutMs })
        }
        await this.snap("in-call")

        await Promise.all(this.observers.map((o) => o.onAdmission()))
        return "in-call"
    }
    async unmute() {
        const unmute = teams.unmuteButton(this.page)
        if (await unmute.isVisible().catch(() => false)) {
            await unmute.click()
            console.log("[teams] unmuted")
        } else {
            console.log("[teams] mic already on (or unmute button not found)")
        }
        await Promise.all(this.observers.map((o) => o.onUnmute()))
    }
    async leave() {
        const leave = teams.leaveButton(this.page)
        await leave.click()
        await leave.waitFor({ state: "hidden", timeout: 15_000 })
        await this.snap("left")
        await Promise.all(this.observers.map((o) => o.onLeave()))
    }



    // used to collect data for WAV file (44-byte header + samples)
    public chunks: { start: number, pcm: Int16Array }[] = []
    private lastStart: number | null = null
    private windowPeak = 0
    async onPcm(start: number, samples: number[]) {
        // JSON array -> 16bit audio in an int array
        const pcm = Int16Array.from(samples)
        for (let i = 0; i < pcm.length; i++) {
            const a = Math.abs(pcm[i])
            if (a > this.windowPeak) this.windowPeak = a
        }
        if (this.lastStart !== null && start !== this.lastStart + pcm.length) {
            console.log(`[audio] gap: expected ${this.lastStart + pcm.length}, got ${start}`)
        }
        this.lastStart = start
        this.chunks.push({ start, pcm })
        if (this.chunks.length % 10 === 0) {
            const seconds = this.chunks.reduce((sum, c) => sum + c.pcm.length, 0) / SAMPLE_RATE
            console.log(`[audio] ${this.chunks.length} chunks, ${seconds.toFixed(1)} s (peak=${this.windowPeak})`)
            this.windowPeak = 0
        }

        await Promise.all(this.observers.map((o) => o.onAudio(start, pcm, this.speakers)))
    }

    // Participants Teams currently shows as speaking, without the bot itself
    public speakers: string[] = []
    public botName = ""
    onSpeakers(names: string[]) {
        const speakers = names.filter((n) => n !== this.botName)
        if (speakers.join("\n") === this.speakers.join("\n")) return
        this.speakers = speakers
        console.log(`[speakers] ${speakers.length ? speakers.join(", ") : "(nobody)"}`)
    }

    async startSpeakerTracking({ debug = false } = {}) {
        await this.page.evaluate(speakerObserver, speakerSelectors)
        if (debug) await this.page.evaluate(domChangeLogger)
    }
}

export class TeamsManager extends TeamsAdapter implements BotListener {
    private speakQueue: Promise<void> = Promise.resolve()
    public replyChunks: { start: number, pcm: Int16Array }[] = []
    private replySampleOffset = 0

    constructor(page: Page, observers: TeamsEventListener[], config: TeamsAdapterConfig) {
        super(page, observers, config)
    }

    // Process received agent events
    async handleAudioFrame(frame: Int16Array) {
        this.replyChunks.push({ start: this.replySampleOffset, pcm: frame })
        this.replySampleOffset += frame.length
        this.speakQueue = this.speakQueue
            .then(() => speakSamples(this.page, frame))
            .catch((err) => console.error("[speak] failed ", err))
    }
    // Process received agent events
    handleJsonEvent(event: any): void {
        this.sendMessage(JSON.stringify(event, null, 4))

    }
    async sendMessage(msg: string) {
        // TODO: Send msg into chat
    }
}
