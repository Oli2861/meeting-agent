
export interface BotListener {
    handleAudioFrame(audio: Int16Array): void
    handleJsonEvent(event: any): void
}
