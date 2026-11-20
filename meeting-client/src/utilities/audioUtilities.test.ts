import { test } from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { readWav16k, toFrame, writeWav } from "./audioUtilities.ts"

const tmpWav = () => path.join(fs.mkdtempSync(path.join(os.tmpdir(), "wav-")), "out.wav")

test("toFrame reads little-endian int16 samples", () => {
    const frame = toFrame(Int16Array.of(1, -2, 32767).buffer)
    assert.deepEqual(Array.from(frame), [1, -2, 32767])
})

test("toFrame drops a trailing odd byte", () => {
    const buf = new Uint8Array([1, 0, 2, 0, 9]).buffer
    assert.deepEqual(Array.from(toFrame(buf)), [1, 2])
})

test("writeWav places chunks at their sample index and fills gaps with silence", () => {
    const file = tmpWav()
    writeWav(file, [
        { start: 4, pcm: Int16Array.of(7, 8) },
        { start: 0, pcm: Int16Array.of(1, 2) },
    ])
    assert.deepEqual(Array.from(readWav16k(file)), [1, 2, 0, 0, 7, 8])
})

test("writeWav size follows sample indexes, not seconds", () => {
    const file = tmpWav()
    writeWav(file, [{ start: 16000, pcm: new Int16Array(1600) }])
    assert.equal(fs.statSync(file).size, 44 + (16000 + 1600) * 2)
})

test("writeWav writes nothing for no chunks", () => {
    const file = tmpWav()
    writeWav(file, [])
    assert.equal(fs.existsSync(file), false)
})
