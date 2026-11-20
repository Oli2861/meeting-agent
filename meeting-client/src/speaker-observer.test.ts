import { after, before, test } from "node:test"
import assert from "node:assert/strict"
import os from "node:os"
import path from "node:path"
import { chromium, type Browser, type Page } from "playwright"
import { speakerObserver, type SpeakerSelectors } from "./speaker-observer.ts"
import { TeamsManager } from "./teams-adapter.ts"
import { speakerSelectors } from "./selectors.ts"

const selectors: SpeakerSelectors = {
    tile: ".tile",
    speaking: ".ring.on",
    name: ".name",
}

const GRID = `
    <div class="tile"><div class="ring"></div><span class="name">Anna</span></div>
    <div class="tile"><div class="ring"></div><span class="name">Ben</span></div>
    <div class="tile" aria-label="Chris"><div class="ring"></div></div>
`

let browser: Browser
before(async () => { browser = await chromium.launch() })
after(async () => { await browser.close() })

async function observe(): Promise<{ page: Page, reports: string[][] }> {
    const page = await browser.newPage()
    const reports: string[][] = []
    await page.exposeFunction("onSpeakers", (names: string[]) => { reports.push(names) })
    await page.setContent(GRID)
    await page.evaluate(speakerObserver, selectors)
    return { page, reports }
}

const setSpeaking = (page: Page, index: number, on: boolean) =>
    page.evaluate(([i, on]) => document.querySelectorAll(".ring")[i as number].classList.toggle("on", on as boolean), [index, on])

const settle = (page: Page) => page.evaluate(() => new Promise((r) => setTimeout(r, 50)))

test("reports who is speaking whenever the set changes", async () => {
    const { page, reports } = await observe()
    await setSpeaking(page, 0, true)
    await settle(page)
    await setSpeaking(page, 1, true)
    await settle(page)
    await setSpeaking(page, 0, false)
    await settle(page)
    await setSpeaking(page, 1, false)
    await settle(page)
    assert.deepEqual(reports, [[], ["Anna"], ["Anna", "Ben"], ["Ben"], []])
    await page.close()
})

test("falls back to the tile's aria-label for the name", async () => {
    const { page, reports } = await observe()
    await setSpeaking(page, 2, true)
    await settle(page)
    assert.deepEqual(reports.at(-1), ["Chris"])
    await page.close()
})

test("ignores DOM changes that don't change who is speaking", async () => {
    const { page, reports } = await observe()
    await page.evaluate(() => document.querySelector(".name")!.setAttribute("title", "x"))
    await settle(page)
    assert.deepEqual(reports, [[]])
    await page.close()
})

test("TeamsManager leaves out the bot's own name", () => {
    const teams = new TeamsManager({} as Page, [], { screenshotDir: path.join(os.tmpdir(), "speaker-test") })
    teams.botName = "Meeting Bot"
    teams.onSpeakers(["Anna", "Meeting Bot"])
    assert.deepEqual(teams.speakers, ["Anna"])
    teams.onSpeakers(["Meeting Bot"])
    assert.deepEqual(teams.speakers, [])
})

test("Teams-shaped tiles: name from the stream wrapper, machine ids ignored", async () => {
    const page = await browser.newPage()
    const reports: string[][] = []
    await page.exposeFunction("onSpeakers", (names: string[]) => { reports.push(names) })
    await page.setContent(`
        <div data-tid="Jane Doe" data-stream-type="Video"><div data-tid="voice-level-stream-outline" aria-label="Jane Doe"></div></div>
        <div data-tid="video-stream-2" data-stream-type="Video"><div data-tid="voice-level-stream-outline" aria-label="speaking"></div></div>
    `)
    await page.evaluate(speakerObserver, speakerSelectors)
    await page.evaluate(() => document.querySelector('[data-tid="voice-level-stream-outline"]')!.setAttribute("aria-label", "Jane Doe is speaking"))
    await settle(page)
    await page.evaluate(() => document.querySelector('[data-tid="voice-level-stream-outline"]')!.setAttribute("aria-label", "Jane Doe is not speaking"))
    await settle(page)
    assert.deepEqual(reports, [[], ["Jane Doe"], []])
    await page.close()
})
