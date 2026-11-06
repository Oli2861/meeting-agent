// Code behind AudowWorkletNode; in AudioWorkletGlobalScore, runs on Web Audio rendering thread
class MyProcessor extends AudioWorkletProcessor {
    constructor() {
        super()
        this.sampleCounter = 0
        this.nextReport = 1 // next full second
    }

    process(inputs) {
        const channel = inputs[0][0] // first input, first channel
        if (channel) {
            this.sampleCounter += channel.length     // 128 samples
            const seconds = this.sampleCounter / sampleRate
            if (seconds >= this.nextReport) {
                this.port.postMessage(this.nextReport)
                this.nextReport++
            }
        }
        return true
    }
}

registerProcessor("tap-processor", MyProcessor)
