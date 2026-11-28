#!/bin/bash
# Start Ollama in the background.
/bin/ollama serve &
# Record Process ID.
pid=$!

# Wait until the server answers (at most 60 s).
for _ in $(seq 1 60); do
    ollama list >/dev/null 2>&1 && break
    sleep 1
done
ollama list >/dev/null 2>&1 || { echo "Ollama did not start" >&2; exit 1; }

ollama pull qwen3:30b-a3b-instruct-2507-q4_K_M

# Wait for Ollama process to finish.
wait $pid
