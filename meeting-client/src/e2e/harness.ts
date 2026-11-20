import { spawn, type ChildProcess } from "node:child_process"
import net from "node:net"

export const SAMPLE_RATE = 16000
const FRAME = 320 // 20 ms envelope frames
const MIN_CORRELATION = 0.5
const MIN_ENERGY_RATIO = 4

export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

export function start(name: string, cmd: string, args: string[], cwd: string, onLine?: (line: string) => void) {
    const child = spawn(cmd, args, { cwd, detached: true })
    for (const stream of [child.stdout, child.stderr]) {
        let rest = ""
        stream.on("data", (d: Buffer) => {
            const lines = (rest + d.toString()).split("\n")
            rest = lines.pop() ?? ""
            for (const line of lines) {
                console.log(`[${name}] ${line}`)
                onLine?.(line)
            }
        })
    }
    return child
}

export function stop(child: ChildProcess | undefined) {
    if (child?.pid && child.exitCode === null) {
        try { process.kill(-child.pid, "SIGTERM") } catch { }
    }
}

export async function waitForPort(port: number, timeoutMs = 30_000) {
    const deadline = Date.now() + timeoutMs
    while (Date.now() < deadline) {
        const open = await new Promise<boolean>((resolve) => {
            const s = net.connect(port, "127.0.0.1")
            s.once("connect", () => { s.destroy(); resolve(true) })
            s.once("error", () => resolve(false))
        })
        if (open) return
        await sleep(250)
    }
    throw new Error(`port ${port} not open after ${timeoutMs} ms`)
}

export function startBackend() {
    return start("backend", "uv", ["run", "python", "src/main.py"], "../meeting-backend")
}

export function envelope(samples: Int16Array): number[] {
    const env: number[] = []
    for (let i = 0; i + FRAME <= samples.length; i += FRAME) {
        let sum = 0
        for (let j = i; j < i + FRAME; j++) sum += samples[j] * samples[j]
        env.push(Math.sqrt(sum / FRAME))
    }
    return env
}

export function rms(samples: Int16Array): number {
    let sum = 0
    for (const s of samples) sum += s * s
    return Math.sqrt(sum / Math.max(1, samples.length))
}

// Best normalized cross-correlation of the reference envelope against the recording, over all lags
export function bestCorrelation(ref: number[], rec: number[]) {
    const mean = (a: number[]) => a.reduce((s, v) => s + v, 0) / a.length
    const r = ref.map((v) => v - mean(ref))
    const rNorm = Math.sqrt(r.reduce((s, v) => s + v * v, 0))
    let best = { corr: -1, lag: 0 }
    for (let lag = 0; lag + r.length <= rec.length; lag++) {
        const win = rec.slice(lag, lag + r.length)
        const m = mean(win)
        let dot = 0, wNorm = 0
        for (let i = 0; i < r.length; i++) {
            const w = win[i] - m
            dot += r[i] * w
            wNorm += w * w
        }
        const corr = dot / (rNorm * Math.sqrt(wNorm) || 1)
        if (corr > best.corr) best = { corr, lag }
    }
    return best
}

// Did `recording` contain `spoken` clearly above the `baseline` noise?
export function heardItself(spoken: Int16Array, baseline: Int16Array, recording: Int16Array) {
    const { corr, lag } = bestCorrelation(envelope(spoken), envelope(recording))
    const energyRatio = rms(recording) / Math.max(1, rms(baseline))
    console.log(`[test] correlation ${corr.toFixed(2)} (min ${MIN_CORRELATION}), delay ${(lag * FRAME / SAMPLE_RATE).toFixed(2)} s`)
    console.log(`[test] energy ratio echo/baseline ${energyRatio.toFixed(1)} (min ${MIN_ENERGY_RATIO})`)
    return corr >= MIN_CORRELATION && energyRatio >= MIN_ENERGY_RATIO
}
