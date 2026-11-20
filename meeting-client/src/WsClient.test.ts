import { test } from "node:test"
import assert from "node:assert/strict"
import { encodePcmFrame } from "./WsClient.ts"

const decode = (frame: ArrayBuffer) => {
    const bytes = new Uint8Array(frame)
    const text = new TextDecoder().decode(bytes)
    const end = text.indexOf("\r\n\r\n")
    const headerBytes = new TextEncoder().encode(text.slice(0, end)).length + 4
    return { header: JSON.parse(text.slice(0, end)), pcm: new Int16Array(frame.slice(headerBytes)) }
}

test("frame is JSON header, blank line, then int16 PCM", () => {
    const frame = encodePcmFrame(Int16Array.of(1, -2, 32767), ["Anna", "Ben"])
    const { header, pcm } = decode(frame)
    assert.deepEqual(header, { speakers: ["Anna", "Ben"] })
    assert.deepEqual(Array.from(pcm), [1, -2, 32767])
})

test("frame with nobody speaking has an empty speaker list", () => {
    const text = new TextDecoder().decode(encodePcmFrame(Int16Array.of(0), []))
    assert.ok(text.startsWith('{"speakers":[]}\r\n\r\n'))
})

test("only the view's samples are sent, not the whole underlying buffer", () => {
    const view = new Int16Array(Int16Array.of(9, 1, 2, 9).buffer, 2, 2)
    assert.deepEqual(Array.from(decode(encodePcmFrame(view, [])).pcm), [1, 2])
})

test("non-ASCII names survive the header", () => {
    assert.deepEqual(decode(encodePcmFrame(Int16Array.of(0), ["Jürgen Müller"])).header.speakers, ["Jürgen Müller"])
})
