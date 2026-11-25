#!/bin/bash
# Local AI setup for Personal Finance OS (Mac).
# Installs nothing silently: it checks Ollama, then downloads one model.
# Usage: ./setup.sh            (default model: llama3.2:3b, ~2 GB, fine on 8 GB RAM)
#        ./setup.sh qwen2.5:7b (better tagging, ~4.7 GB, needs 16 GB RAM)
set -e
MODEL="${1:-llama3.2:3b}"

if ! command -v ollama >/dev/null 2>&1; then
  echo "Ollama is not installed."
  echo "Install it one of these ways, then run this script again:"
  echo "  1) Download the Mac app from https://ollama.com/download"
  echo "  2) Or with Homebrew:  brew install ollama"
  exit 1
fi

if ! curl -s http://127.0.0.1:11434/api/tags >/dev/null; then
  echo "Starting Ollama in the background..."
  (ollama serve >/dev/null 2>&1 &)
  sleep 3
fi

if [ -n "$OLLAMA_HOST" ] && [[ "$OLLAMA_HOST" != *"127.0.0.1"* ]] && [[ "$OLLAMA_HOST" != *"localhost"* ]]; then
  echo "WARNING: OLLAMA_HOST is set to '$OLLAMA_HOST'. Other devices may be able to reach your AI."
  echo "         For privacy, unset it:  unset OLLAMA_HOST"
fi

echo "Downloading model $MODEL (one-time, needs internet)..."
ollama pull "$MODEL"

echo "$MODEL" > "$(dirname "$0")/model.txt"
echo
echo "Done. Model saved as default: $MODEL"
echo "Now test it:  python3 check_setup.py"
