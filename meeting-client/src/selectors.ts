import type { Page } from "playwright"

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
