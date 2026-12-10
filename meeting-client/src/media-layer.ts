// Injected into the meeting page via page.addInitScript, before any page script runs.
// Hooks RTCPeerConnection, taps every remote audio track, and turns it into
// 100 ms chunks of 16 kHz, 16-bit mono PCM.
// Passed to page.addInitScript as a function: Playwright sends its source text to the page,
// so it must not use imports or variables from outside its body (types are fine: they are stripped).

// Shared audio graph, created once per page
interface AudioNodes {
    tapNode: AudioWorkletNode               // receives remote audio, emits PCM chunks
    playerNode: AudioWorkletNode            // plays queued PCM into the fake mic
    micDest: MediaStreamAudioDestinationNode // fake mic stream handed to Teams
}

export function mediaLayer() {
    // Runs on the audio thread. Loaded from a Blob URL because Teams won't serve our file.
    const processor = `
    class MyProcessor extends AudioWorkletProcessor {
        constructor() {
            super()
            this.chunkSize = Math.round(sampleRate / 10) // 1/10 of sampling rate 1600 samples = 100 ms at 16 kHz
            this.chunk = new Int16Array(this.chunkSize) // Buffer
            this.fill = 0 // Counts buffer filling state
            this.samplesSeen = 0 // total since start; used as shared clock
            this.port.postMessage({ type: "started", sampleRate })
        }

        handleWithBuffer(channel) {
            // Iterate over 128 samples
            for (let i = 0; i < channel.length; i++) {
                // Clamp to prevent overshoot & scale into 16 bit range: Float32 in [-1, 1] -> Int16 in [-32768, 32767]
                const s = Math.max(-1, Math.min(1, channel[i]))
                this.chunk[this.fill++] = s < 0 ? s * 32768 : s * 32767
                this.considerFlush(i)
            }
            this.samplesSeen += channel.length
        }

        considerFlush(i) {
            if (this.fill === this.chunkSize) {
                // Buckets forst sample = seen samples + progress into bucket - bucket size
                const start = this.samplesSeen + i + 1 - this.chunkSize
                // Transfer the buffer instead of copying it
                // Send to main thread, transfer memory instead of copying. Send as Pulse-Code Modulation (PCM) -> list of nums where each is the loudness of the soundwave at one pit; described through sample rate (16000 for 16 kHz), bit depth (16 bits -> -32768 to 32767, channels (mono -> 1)
                this.port.postMessage({ type: "pcm", start, pcm: this.chunk }, [this.chunk.buffer])
                // Create new Bucekt
                this.chunk = new Int16Array(this.chunkSize)
                this.fill = 0
            }
        }

        process(inputs) {
            const channel = inputs[0][0] // input 0, channel 0
            if (channel) this.handleWithBuffer(channel)
            return true
        }
    }
    registerProcessor("tap-processor", MyProcessor)

    // Plays queued Int16 chunks; outputs silence when the queue is empty.
    class PlayerProcessor extends AudioWorkletProcessor {
        constructor() {
            super()
            this.queue = []
            this.current = null
            this.pos = 0
            this.playing = false
            this.port.onmessage = (e) => {
                const m = e.data
                if (m.type === "pcm") this.queue.push(m.pcm)
                if (m.type === "clear") { this.queue = []; this.current = null; this.pos = 0 }
            }
        }

        process(inputs, outputs) {
            const out = outputs[0][0]
            for (let i = 0; i < out.length; i++) {
                if (!this.current || this.pos >= this.current.length) {
                    this.current = this.queue.shift() || null
                    this.pos = 0
                    if (!this.current) {
                        out.fill(0, i)
                        if (this.playing) { this.playing = false; this.port.postMessage({ type: "drained" }) }
                        return true
                    }
                    this.playing = true
                }
                out[i] = this.current[this.pos++] / 32768
            }
            return true
        }
    }
    registerProcessor("player-processor", PlayerProcessor)
    `


    let ctx: AudioContext
    let audio: Promise<AudioNodes> | null = null
    function ensureAudio() {
        if (!audio) {
            audio = (async () => {
                // Create audio ctx
                ctx = new AudioContext({ sampleRate: 16000 })
                if (ctx.state !== "running") await ctx.resume()
                console.log("page: context", ctx.state, ctx.sampleRate, "Hz")

                // Load processor as fake file
                const blob = new Blob([processor], { type: "application/javascript" })
                await ctx.audioWorklet.addModule(URL.createObjectURL(blob))
                console.log("page: worklet module loaded")

                // Audio input node
                const n = new AudioWorkletNode(ctx, "tap-processor")
                n.connect(ctx.destination)
                n.onprocessorerror = (e) => console.log("page: processor error", e.message ?? e)
                n.port.onmessage = (e) => {
                    const m = e.data
                    if (m.type === "started") console.log("page: worklet started at", m.sampleRate, "Hz")
                    if (m.type === "pcm") {
                        // console.log("page: chunk", m.start, m.pcm.length)
                        window.onPcm(m.start, Array.from(m.pcm))
                    }
                }

                // Audio output node
                const micDest = ctx.createMediaStreamDestination()
                const playerNode = new AudioWorkletNode(ctx, "player-processor", {
                    numberOfInputs: 0,
                    outputChannelCount: [1],
                })
                playerNode.connect(micDest)
                playerNode.onprocessorerror = (e) => console.log("page: player processor error", e.message ?? e)
                playerNode.port.onmessage = (e) => {
                    if (e.data.type === "drained") console.log("page: playback drained")
                }

                return { tapNode: n, playerNode, micDest }
            })()
        }
        return audio
    }

    const originalGetUserMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    navigator.mediaDevices.getUserMedia = async (constraints) => {
        if (!constraints?.audio) return originalGetUserMedia(constraints)

        const { micDest } = await ensureAudio()
        const tracks = [micDest.stream.getAudioTracks()[0].clone()]
        if (constraints.video) {
            const video = await originalGetUserMedia({ video: constraints.video })
            tracks.push(...video.getVideoTracks())
        }
        console.log("page: getUserMedia -> fake mic")
        return new MediaStream(tracks)
    }
    window.__botSpeak = async (samples) => {
        const { playerNode } = await ensureAudio()
        const pcm = Int16Array.from(samples)
        playerNode.port.postMessage({ type: "pcm", pcm }, [pcm.buffer])
    }

    window.__botStopSpeaking = async () => {
        const { playerNode } = await ensureAudio()
        playerNode.port.postMessage({ type: "clear" })
    }

    // Hook into RTC connection
    class MyRTCPeerConnection extends RTCPeerConnection {
        constructor(...args: ConstructorParameters<typeof RTCPeerConnection>) {
            super(...args)
            this.addEventListener("track", this.#onTrack)
        }

        // Remote track arrives
        #onTrack = async (ev: RTCTrackEvent) => {
            if (ev.track.kind !== "audio") return
            const track = ev.track
            const receiver = ev.receiver
            console.log("page: tapped remote audio track", track.id, `enabled=${track.enabled} muted=${track.muted}`)

            try {
                const { tapNode: n } = await ensureAudio()
                const stream = new MediaStream([track])
                // Chromium gives Web Audio only silence for a remote WebRTC track that no media element plays.
                // Keep the muted sink in the DOM so Chromium does not suspend or collect it.
                const sink = document.createElement("audio")
                sink.muted = true
                sink.autoplay = true
                sink.style.display = "none"
                sink.srcObject = stream
                document.body?.appendChild(sink)
                sink.play().catch((e) => console.log("page: sink play failed", e instanceof Error ? e.message : e))
                const srcNode = ctx.createMediaStreamSource(stream)
                srcNode.connect(n)
                console.log("page: source connected", track.id)

                track.addEventListener("ended", () => {
                    console.log("page: track ended", track.id)
                    srcNode.disconnect()
                    sink.srcObject = null
                    sink.remove()
                })
                track.addEventListener("mute", () => console.log("page: track muted", track.id))
                track.addEventListener("unmute", async () => {
                    if (ctx.state !== "running") await ctx.resume()
                    if (sink.paused) {
                        sink.play().catch((e) => console.log("page: sink play on unmute failed", e instanceof Error ? e.message : e))
                    }
                    console.log(
                        "page: track unmuted",
                        track.id,
                        `enabled=${track.enabled} ctx=${ctx.state} sinkPaused=${sink.paused}`
                    )
                    // Log inbound RTP stats shortly after unmute to verify real audio packets arrive
                    setTimeout(async () => {
                        try {
                            const stats = await receiver.getStats()
                            stats.forEach((r: any) => {
                                if (r.type === "inbound-rtp" && r.kind === "audio") {
                                    console.log(
                                        "page: rtp stats",
                                        track.id,
                                        `bytes=${r.bytesReceived} packets=${r.packetsReceived} audioLevel=${r.audioLevel ?? "n/a"}`
                                    )
                                }
                            })
                        } catch { /* ignore */ }
                    }, 1500)
                })
            } catch (e) {
                console.log("page: tap failed", e instanceof Error ? e.message : e)
            }
        }
    }

    window.RTCPeerConnection = MyRTCPeerConnection
}
