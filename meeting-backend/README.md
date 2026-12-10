# Meeting Agent Backend

Real-time voice meeting assistant backend. Receives 16 kHz mono 16-bit PCM audio + active speaker metadata from `meeting-client` over WebSocket (`/agent/ws`), transcribes speech, decides when a turn ended and whether to speak, and streams synthesized German (default) PCM audio back to the meeting.

## How Audio Flows End-to-End

```mermaid
flowchart TD
    subgraph Client["meeting-client (Playwright + Teams Web)"]
        RTC["MyRTCPeerConnection.#onTrack (media-layer.ts)"]
        TAP["MyProcessor.process -> window.onPcm (16 kHz Int16, 100 ms)"]
        SPK["speakerObserver -> TeamsAdapter.onSpeakers"]
        ADAPT["TeamsAdapter.onPcm (teams-adapter.ts)"]
        WSC["WsClient.onAudio -> sendPcmFrame / encodePcmFrame"]
        WSC_IN["WsClient message -> toFrame -> TeamsManager.handleAudioFrame"]
        PLAY["speakSamples -> window.__botSpeak -> PlayerProcessor.process"]

        RTC --> TAP --> ADAPT --> WSC
        SPK --> ADAPT
        WSC_IN --> PLAY
    end

    subgraph Backend["meeting-backend (FastAPI + asyncio)"]
        ROUTER["agent_websocket_endpoint (router.py)"]
        CM["ConnectionManager.handle_binary -> split_header_pcm"]
        HPCM["MeetingService.handle_pcm"]

        subgraph Ingest["Per-Session State (Session)"]
            SEG["SpeechSegmenter.segment -> StreamingVad.feed / _cut"]
            BUF["AudioBuffer.append & cut + SpeakerTimeline.add & speaker"]
            TT["TurnTracker.feed -> StreamingVad.feed"]
        end

        CHECK["MeetingService._check_turn"]
        ST["SmartTurnDetector.probability_complete -> _predict"]
        ONPRED["TurnTracker.on_prediction -> _end_turn"]
        TURNEND["MeetingService._on_turn_ended (cancels old response_task)"]

        QUEUE["MeetingService._queue_segment -> _transcribe"]
        WH["WhisperTranscriber.transcribe -> _transcribe"]
        STORES["InMemoryTranscriptStore.add & InMemoryConversationStore.add"]

        RESP["MeetingService._respond_to_turn (waits pending _transcribe)"]
        READ["InMemoryConversationStore.read_session"]
        AGENT["DspyMeetingAgent.__call__ -> response_agent.acall"]
        TTS["PiperTextToSpeech.synthesize -> _synthesize"]
        OUT["WebSocketOutput.send_audio"]

        ROUTER --> CM --> HPCM
        HPCM --> SEG
        SEG --> BUF
        HPCM --> TT
        BUF -.->|"AudioBuffer.cut / SpeakerTimeline.speaker"| TT

        SEG -->|"SpeechSegment"| QUEUE
        TT -->|"TurnCheck (last 8 s)"| CHECK --> ST --> ONPRED
        ONPRED -->|"TurnEnded (prob >= 0.5)"| TURNEND
        TT -->|"TurnEnded (3 s fallback)"| TURNEND

        TURNEND -->|"SpeechSegmenter.close_at(end)"| QUEUE
        QUEUE --> WH -->|"non-empty text"| STORES

        TURNEND --> RESP
        RESP --> READ --> AGENT
        AGENT -->|"prob >= 0.6 & answer"| TTS --> OUT
        OUT -->|"persist assistant Message"| STORES
    end

    WSC ==>|"WS binary: {speakers}\r\n\r\nPCM"| ROUTER
    OUT ==>|"WS binary: raw 16 kHz PCM"| WSC_IN
```

### Step-by-step
1. **Capture (`meeting-client`)**: `media-layer.ts` hooks `RTCPeerConnection`, taps remote audio tracks through an `AudioWorklet` (`tap-processor`) into 100 ms chunks of 16 kHz mono Int16 PCM, and pairs each chunk with the currently active speaker names from `speaker-observer.ts`. `WsClient.ts` sends each frame as `{"speakers":[...]}\r\n\r\n<pcm>` over `ws://localhost:8080/agent/ws`. (At shutdown, `join.ts` writes incoming audio to `out/meeting.wav` and bot replies to `out/bot-reply.wav`.)
2. **Ingest & Segmentation (`MeetingService` + `SpeechSegmenter`)**: `ConnectionManager.handle_binary` splits the header/PCM and calls `MeetingService.handle_pcm`. `SpeechSegmenter` appends audio to a 35 s rolling `AudioBuffer`, records speaker intervals in `SpeakerTimeline`, and runs Silero VAD (500 ms silence, 30 s max chunk) to emit `SpeechSegment`s.
3. **Turn Detection (`TurnTracker` + `SmartTurnDetector`)**: In parallel, `TurnTracker` runs a faster Silero VAD (200 ms pause). On each pause it cuts the last 8 s from `AudioBuffer` and asks `SmartTurnDetector` (ONNX) whether the speaker finished their turn (`prob >= 0.5`), with a 3 s silence fallback.
4. **Transcription (`WhisperTranscriber`)**: Each `SpeechSegment` (plus any remaining speech cut immediately via `close_at(event.end)` when a turn ends) is transcribed on a background thread with `faster-whisper` (`language="de"`). Non-empty transcripts are stored in `InMemoryTranscriptStore` and `InMemoryConversationStore`.
5. **Decision & Reply (`DspyMeetingAgent` + `PiperTextToSpeech`)**: `_respond_to_turn` waits for in-flight transcriptions of that session (up to 10 s), cancels any older in-flight reply for the same session, and passes the session history to `DspyMeetingAgent` (loading any model-specific optimized prompt from `data/`). If `should_speak_prob >= 0.6` and `answer` is non-empty, `PiperTextToSpeech` synthesizes 16 kHz PCM, `WebSocketOutput.send_audio` sends the raw PCM bytes back over the WebSocket, and the assistant message is saved to `conversation_store`.
6. **Playback (`meeting-client`)**: `WsClient.ts` forwards incoming binary frames to `TeamsManager.handleAudioFrame` -> `speakSamples` -> `player-processor`, which feeds the fake microphone stream (`getUserMedia`) back into Teams.

## Setup

##### Linux
```bash
sudo apt-get update
sudo apt-get install portaudio19-dev # for https://github.com/pipecat-ai/smart-turn
```
##### Mac
```bash
brew install portaudio # for https://github.com/pipecat-ai/smart-turn
```

- TODO
    - Consent in chat
    - Updates / events from bot in chat
    - Transcripts + Audio with deletion after set period + settings to not store
    - Logs with OTEL

## Latency Measurements

Measured on Apple Silicon (macOS) using the same ~4.7 s German utterance (`"Meeting Bot, wir liefern am Freitag. Kannst du kurz bestätigen, wann wir liefern?"`), 1 warmup + 3 runs per configuration, all `large-v3-turbo` (`language="de"`, `condition_on_previous_text=False`). All backends produced the same transcript.

### Whisper Backend Comparison (`large-v3-turbo`)

| Backend | Device / Precision | Decoding | Median | Runs (s) | vs `mps beam=5` |
|---|---|---|---:|---|---:|
| `mlx-whisper` (`mlx-community/whisper-large-v3-turbo`) | Apple Metal (MLX, fp16) | greedy | **1.31 s** | 1.32, 1.31, 1.21 | **1.85× faster** |
| `faster-whisper` | `mps` / `float16` | `beam_size=1` | **1.98 s** | 1.98, 2.06, 1.94 | 1.23× faster |
| `faster-whisper` | `mps` / `float16` | `beam_size=5` | **2.43 s** | 2.43, 2.43, 2.11 | 1.00× (baseline) |
| `faster-whisper` | `cpu` / `int8` | `beam_size=1` | **6.62 s** | 6.57, 6.64, 6.62 | 0.37× |
| `faster-whisper` | `cpu` / `int8` | `beam_size=5` | **7.02 s** | 7.01, 7.02, 9.89 | 0.35× |

### End-to-End Pipeline Breakdown (`tests/test_e2e_latency.py`)

| Config | Smart Turn v3 | Whisper | Agent (uncached) | Piper TTS (`de`) | Total |
|---|---:|---:|---:|---:|---:|
| `faster-whisper` `small` (MPS, `beam=5`, no LLM) | 0.04 s | 0.80 s | — | 0.04 s | **0.95 s** |
| `faster-whisper` `large-v3-turbo` (MPS, `beam=5`, no LLM) | 0.03 s | 3.06 s | — | 0.05 s | **3.23 s** |
| `mlx-whisper` `large-v3-turbo` (MLX, no LLM) | 0.04 s | 1.15 s | — | 0.14 s | **1.41 s** |
| **`mlx-whisper` `large-v3-turbo` + Ollama `qwen3:30b-a3b`** | **0.03 s** | **1.45 s** | **2.06 s** | **0.22 s** | **3.85 s** |
