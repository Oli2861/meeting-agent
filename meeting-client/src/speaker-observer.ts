// Runs in the meeting page (via page.evaluate), so it must not use imports or outside variables.

export interface SpeakerSelectors {
    tile: string            // one element per participant
    speaking: string        // matches the tile, or an element inside it, while that participant speaks
    nameAttribute?: string  // attribute on the tile holding the display name; tried first
    name: string            // element inside the tile holding the display name; falls back to the tile's aria-label
}

// Reports the names of everyone currently speaking to window.onSpeakers, whenever that set changes.
export function speakerObserver(sel: SpeakerSelectors) {
    // Machine ids Teams also puts in name-like attributes: "video-stream-2", "videoTile", "123"
    const machineToken = /^(?:[a-z0-9]+(?:[-_][a-z0-9]+)+|[a-z][a-z0-9]*(?:[A-Z][a-z0-9]*)+|\d+)$/
    const nameOf = (tile: Element) => {
        const candidates = [
            sel.nameAttribute ? tile.getAttribute(sel.nameAttribute) : null,
            tile.querySelector(sel.name)?.textContent,
            tile.getAttribute("aria-label"),
        ]
        for (const c of candidates) {
            const name = c?.trim()
            if (name && !machineToken.test(name)) return name
        }
        return ""
    }
    let last = ""
    const report = () => {
        const names = new Set<string>()
        for (const tile of Array.from(document.querySelectorAll(sel.tile))) {
            if (!tile.matches(sel.speaking) && !tile.querySelector(sel.speaking)) continue
            const name = nameOf(tile)
            if (name) names.add(name)
        }
        const sorted = [...names].sort()
        const key = JSON.stringify(sorted)
        if (key !== last) {
            last = key
            window.onSpeakers(sorted)
        }
    }
    new MutationObserver(report).observe(document.body, { subtree: true, childList: true, attributes: true })
    report()
}

// Discovery aid: logs every attribute change, so you can see which one flips while someone talks.
export function domChangeLogger() {
    const describe = (el: Element) => {
        const tid = el.getAttribute("data-tid") ?? el.getAttribute("data-cid") ?? ""
        const label = el.getAttribute("aria-label") ?? ""
        return `<${el.tagName.toLowerCase()}${tid ? ` data-tid="${tid}"` : ""}${label ? ` aria-label="${label.slice(0, 60)}"` : ""}>`
    }
    new MutationObserver((mutations) => {
        for (const m of mutations) {
            if (m.type !== "attributes" || !(m.target instanceof Element)) continue
            // Inline styles churn everywhere; keep them only on the voice-level outline, which animates while speaking
            if (m.attributeName === "style" && m.target.getAttribute("data-tid") !== "voice-level-stream-outline") continue
            const value = m.target.getAttribute(m.attributeName!) ?? ""
            console.log(`page: dom ${describe(m.target)} ${m.attributeName}="${value.slice(0, 120)}"`)
        }
    }).observe(document.body, { subtree: true, attributes: true })
}
