#!/bin/bash
set -euo pipefail

URL="http://localhost:11434"

if ! curl -sf "$URL/api/version" >/dev/null 2>&1; then
    echo "Ollama is not running at $URL"
    exit 0
fi

# Unload any models currently resident in memory first
if command -v ollama >/dev/null; then
    while read -r model _; do
        [ -z "$model" ] && continue
        echo "Unloading $model"
        ollama stop "$model" >/dev/null 2>&1 || true
    done < <(ollama ps 2>/dev/null | tail -n +2)
fi

echo "Stopping Ollama server"
pkill -TERM -f "ollama serve" 2>/dev/null || true

for _ in $(seq 1 10); do
    curl -sf "$URL/api/version" >/dev/null 2>&1 || {
        echo "Ollama stopped"
        exit 0
    }
    sleep 0.5
done

echo "Ollama still responding at $URL (may be managed by Homebrew/launchd or the Ollama desktop app)" >&2
exit 1
