// Functions shared between Node and the page: media-layer.ts defines __bot*, Node exposes onPcm
declare global {
    interface Window {
        onPcm(start: number, samples: number[]): void
        __botSpeak(samples: number[]): Promise<void>
        __botStopSpeaking(): Promise<void>
    }
}

export {}
