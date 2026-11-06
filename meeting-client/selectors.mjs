export const teams = {
    joinFromBrowser: (page) =>
        page.getByRole("button", { name: /join meeting from this browser|continue on this browser/i }),

    nameInput: (page) => page.getByRole("textbox", { name: /type your name/i }),
    cameraToggle: (page) => page.getByRole("switch", { name: /camera|video/i }),
    joinNow: (page) => page.getByRole("button", { name: /join now/i }),

    lobbyMessage: (page) => page.getByText(/let you in/i),
    unmuteButton: (page) => page.getByRole("button", { name: /^unmute/i }),
    leaveButton: (page) => page.getByRole("button", { name: /^leave$/i }),
}
