
export interface TeamsEventListener {
    onJoin(): Promise<void>
    onAdmission(): Promise<void>
    onUnmute(): Promise<void>
    onLeave(): Promise<void>
    onAudio(idx: number, pcm: Int16Array, speakers: string[]): Promise<void>
}
