#!/bin/bash
set -euo pipefail

MODEL="${1:-qwen3:30b-a3b-instruct-2507-q4_K_M}"
URL="http://localhost:11434"

if ! command -v ollama >/dev/null; then
    echo "ollama not found, install it with: brew install ollama" >&2
    exit 1
fi

if curl -sf "$URL/api/version" >/dev/null; then
    echo "Ollama already running at $URL"
else
    echo "Starting Ollama at $URL (log: /tmp/ollama.log)"
    OLLAMA_KEEP_ALIVE=24h nohup ollama serve >/tmp/ollama.log 2>&1 &
    for _ in $(seq 1 30); do
        curl -sf "$URL/api/version" >/dev/null && break
        sleep 1
    done
    curl -sf "$URL/api/version" >/dev/null || { echo "Ollama did not start, see /tmp/ollama.log" >&2; exit 1; }
fi

ollama pull "$MODEL"
echo "Loading $MODEL into memory"
ollama run "$MODEL" "" >/dev/null
echo "Ready: $MODEL at $URL"
