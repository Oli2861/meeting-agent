import type { BotListener } from "./BotListener.ts";
import { v7 as uuidv7 } from "uuid";
import type { TeamsEventListener } from "./TeamsEventListener.ts";
import { toFrame } from "./utilities/audioUtilities.ts";

export const TeamsLifecycleStep = {
    JOINED: 1,
    ADMITTED: 2,
    UNMUTED: 3,
    LEAVE: 4
} as const;

export type TeamsLifecycleStep =
    (typeof TeamsLifecycleStep)[keyof typeof TeamsLifecycleStep];

export interface BaseEvent {
    id: string;
}

export interface TeamsLifecycleEvent extends BaseEvent {
    type: "teams";
    state: TeamsLifecycleStep;
}

export type Event = TeamsLifecycleEvent /* | OtherEvent */;


const HEADER_END = "\r\n\r\n"

// Binary frame for the backend: JSON header, blank line, then little-endian int16 PCM
export function encodePcmFrame(pcm: Int16Array, speakers: string[]): ArrayBuffer {
    const header = new TextEncoder().encode(JSON.stringify({ speakers }) + HEADER_END)
    const frame = new Uint8Array(header.length + pcm.byteLength)
    frame.set(header)
    frame.set(new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength), header.length)
    return frame.buffer
}


export class WsClient implements TeamsEventListener {
    private socket: WebSocket
    private listeners: BotListener[]

    constructor(listeners: BotListener[] = []) {
        this.listeners = listeners
        this.socket = new WebSocket("ws://localhost:8080/agent/ws")
        this.socket.binaryType = "arraybuffer" // Binary frames received as ArrayBuffer
        this.socket.addEventListener("open", (event) => {
            console.info("ws connection opened ", event)
        });
        this.socket.addEventListener("close", (event) => {
            console.info("ws connection closed ", event)
        })
        this.socket.addEventListener("message", (event) => {
            const data: string | ArrayBuffer | Blob = event.data

            if (typeof data === "string") {

                try {
                    const parsed = JSON.parse(data)
                    this.listeners.forEach((l) => l.handleJsonEvent(parsed))
                    console.log("Message from server ", event.data);
                    return
                } catch (err) {
                    console.error("Failed to parse JSON message: ", err)
                }

            } else if (data instanceof ArrayBuffer) {

                const frame = toFrame(data)
                this.listeners.forEach((l) => l.handleAudioFrame(frame))
                return

            } else if (data instanceof Blob) {

                data
                    .arrayBuffer()
                    .then((buf) => {
                        const pcmFrame = toFrame(buf);
                        this.listeners.forEach((l) => l.handleAudioFrame(pcmFrame))
                    })
                return

            } else {
                throw new Error(`Unexpected data type: ${typeof data}`)
            }
        });
    }

    addListener(listener: BotListener) {
        this.listeners.push(listener)
    }
    removeListener(listener: BotListener): Boolean {
        const index = this.listeners.indexOf(listener)
        if (index === -1)
            return false
        this.listeners.splice(index, 1)
        return true

    }


    waitForConnection(timeoutMs = 5000): Promise<void> {
        return new Promise((resolve, reject) => {
            if (this.socket.readyState === WebSocket.OPEN)
                return resolve()
            if (this.socket.readyState === WebSocket.CLOSED || this.socket.readyState === WebSocket.CLOSING) {
                return reject(new Error('Socket is closed or closing'));
            }
            const timer = setTimeout(() => {
                cleanup()
                reject(new Error(`Connection timed out after ${timeoutMs}ms`))
            }, timeoutMs)

            const onOpen = () => {
                cleanup()
                resolve()
            }

            const onError = (e: any) => {
                cleanup()
                reject(e)
            }

            const cleanup = () => {
                clearTimeout(timer)
                this.socket.removeEventListener("open", onOpen)
                this.socket.removeEventListener("error", onError)
            }
            this.socket.addEventListener("open", onOpen)
            this.socket.addEventListener("error", onError)
        })
    }

    async sendEvent(json: BaseEvent) {
        await this.waitForConnection()
        this.socket.send(JSON.stringify(json))
    }

    async sendPcmFrame(pcmFrame: Int16Array, speakers: string[]) {
        await this.waitForConnection()
        this.socket.send(encodePcmFrame(pcmFrame, speakers))
    }
    async onAudio(idx: number, pcm: Int16Array, speakers: string[]): Promise<void> {
        await this.sendPcmFrame(pcm, speakers)
    }

    async onJoin(): Promise<void> {
        const event: TeamsLifecycleEvent = {
            id: uuidv7(),
            type: "teams",
            state: TeamsLifecycleStep.JOINED
        };
        await this.sendEvent(event)
    }
    async onAdmission(): Promise<void> {
        const event: TeamsLifecycleEvent = {
            id: uuidv7(),
            type: "teams",
            state: TeamsLifecycleStep.ADMITTED
        };
        await this.sendEvent(event)
    }
    async onUnmute(): Promise<void> {
        const event: TeamsLifecycleEvent = {
            id: uuidv7(),
            type: "teams",
            state: TeamsLifecycleStep.UNMUTED
        };
        await this.sendEvent(event)
    }
    async onLeave(): Promise<void> {
        try {
            const event: TeamsLifecycleEvent = {
                id: uuidv7(),
                type: "teams",
                state: TeamsLifecycleStep.LEAVE
            };
            await this.sendEvent(event)
        } catch (e: any) {
            console.error(`Failed to send error event: ${e}`)
        }
    }

}
