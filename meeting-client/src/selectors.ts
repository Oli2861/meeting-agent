import type { Page } from "playwright"
import type { SpeakerSelectors } from "./speaker-observer.ts"

export const teams = {
    joinFromBrowser: (page: Page) =>
        page.getByRole("button", { name: /join meeting from this browser|continue on this browser/i }),

    nameInput: (page: Page) => page.getByRole("textbox", { name: /type your name/i }),
    cameraToggle: (page: Page) => page.getByRole("switch", { name: /camera|video/i }),
    joinNow: (page: Page) => page.getByRole("button", { name: /join now/i }),

    lobbyMessage: (page: Page) => page.getByText(/let you in/i),
    unmuteButton: (page: Page) => page.getByRole("button", { name: /^unmute/i }),
    leaveButton: (page: Page) => page.getByRole("button", { name: /^leave$/i }),
}

// Plain CSS selectors: speaker-observer.ts runs inside the page, where Playwright locators don't exist.
// Based on the Teams detector of Vexa (github.com/Vexa-ai/vexa, Apache-2.0), not yet confirmed by us:
// - tile and name: the stream wrapper carries the display name, e.g. <div data-tid="Jane Doe" data-stream-type="Video">
// - speaking: UNKNOWN. Vexa saw no transitions of .vdi-frame-occlusion in a 13-minute meeting and now also
//   watches the outline's aria-label, inline style changes and new class tokens. Find the real one with
//   SPEAKER_DEBUG=1 (see join.ts).
export const speakerSelectors: SpeakerSelectors = {
    tile: "[data-stream-type][data-tid]",
    nameAttribute: "data-tid",
    name: '[data-tid*="display-name"], [data-tid*="participant-name"]',
    speaking: [
        '[data-tid="voice-level-stream-outline"][aria-label*="speaking" i]:not([aria-label*="not speaking" i])',
        '[data-tid="voice-level-stream-outline"].vdi-frame-occlusion',
        '.vdi-frame-occlusion [data-tid="voice-level-stream-outline"]',
    ].join(", "),
}
