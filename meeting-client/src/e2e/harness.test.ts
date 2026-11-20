import { test } from "node:test"
import assert from "node:assert/strict"
import { readWav16k } from "../utilities/audioUtilities.ts"
import { SAMPLE_RATE, heardItself } from "./harness.ts"

const hello = readWav16k("hello.wav")
const noise = (seconds: number) =>
    Int16Array.from({ length: seconds * SAMPLE_RATE }, () => (Math.random() - 0.5) * 200)

test("heardItself detects a delayed, quieter copy in noise", () => {
    const recording = noise(9)
    const delay = 1.3 * SAMPLE_RATE
    for (let i = 0; i < hello.length; i++) recording[delay + i] += hello[i] * 0.4
    assert.equal(heardItself(hello, noise(2), recording), true)
})

test("heardItself rejects plain noise", () => {
    assert.equal(heardItself(hello, noise(2), noise(9)), false)
})

test("heardItself rejects silence", () => {
    assert.equal(heardItself(hello, new Int16Array(32000), new Int16Array(9 * SAMPLE_RATE)), false)
})
