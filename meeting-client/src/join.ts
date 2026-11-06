// Step 1: join a Teams meeting as a guest, wait for admission, stay a bit, leave.
//
//   node src/join.ts "<meeting-url>" [seconds-in-call]
//   BOT_NAME="Meeting Bot" node src/join.ts "<meeting-url>"
import { chromium } from "playwright"
import { TeamsAdapter } from "./teams-adapter.ts"
import { registerTeamsListeningUtilities, writeWav } from "./listeningUtilities.ts"
import { speakWav } from "./speak.ts"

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
const teams = new TeamsAdapter(page, { screenshotDir: "out/screens" })


let success = false
try {

    await registerTeamsListeningUtilities(page)

    await teams.join(url, name)
    await teams.awaitAdmission()
    await teams.unmute()
    await page.waitForTimeout(3000)
    await speakWav(page, "hello.wav")
    console.log(`[teams] in call, staying ${stayMs / 1000}s`)
    await page.waitForTimeout(stayMs)
    await teams.leave()
    success = true
} catch (e) {
    console.error(`[teams] failed: ${e instanceof Error ? e.message : e}`)
    await teams.snap("error").catch(() => { })
} finally {
    writeWav("out/meeting.wav")
    await browser.close()
}

console.log(success ? "PASS" : "FAIL")
process.exit(success ? 0 : 1)
