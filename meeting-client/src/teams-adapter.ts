import fs from "node:fs"
import type { Page } from "playwright"
import { teams } from "./selectors.ts"

export class TeamsAdapter {
    page: Page
    screenshotDir: string
    step: number

    constructor(page: Page, { screenshotDir = "screens" } = {}) {
        this.page = page
        this.screenshotDir = screenshotDir
        this.step = 0
        fs.mkdirSync(screenshotDir, { recursive: true })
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
        const page = this.page
        await page.goto(TeamsAdapter.browserOnlyUrl(url))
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
    }
    async leave() {
        const leave = teams.leaveButton(this.page)
        await leave.click()
        await leave.waitFor({ state: "hidden", timeout: 15_000 })
        await this.snap("left")
    }
}
