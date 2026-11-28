#!/bin/bash
# Start Personal Finance OS on this computer only (http://127.0.0.1:8765).
# Your data lives outside the repo: $PFOS_DATA_DIR, default ~/hisabh-data (~/pfos-data if you already have it)
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  echo "uv is not installed. Install it with:  curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi
echo "Data folder: ${PFOS_DATA_DIR:-$HOME/hisabh-data (or ~/pfos-data if it exists)}"
echo "Starting Personal Finance OS at http://127.0.0.1:${PFOS_PORT:-8765}  (Ctrl+C to stop)"
uv run pfos
