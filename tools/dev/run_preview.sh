#!/bin/bash
# Run the project_2 app on the private ledger preview data, next to project_1 (port 8765).
#
#   bash tools/dev/run_preview.sh            open http://127.0.0.1:8766  (same PIN as project_1)
#   bash tools/dev/run_preview.sh --rebuild  first rebuild the preview from project_1's latest data
#                                            (your answers on the Waiting page are kept)
set -e
cd "$(dirname "$0")/../.."
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
export PFOS_DATA_DIR="${PFOS_DATA_DIR:-$PWD/private/pfos-data}"
export PFOS_PORT="${PFOS_PORT:-8766}"
V0_DB="${V0_DB:-$HOME/Desktop/project_1/data/finance.db}"

if [ "$1" = "--rebuild" ] || [ ! -f "$PFOS_DATA_DIR/finance.db" ]; then
  echo "Rebuilding the preview from $V0_DB (read-only) ..."
  uv run python tools/dev/build_ledger_preview.py "$V0_DB" "$PFOS_DATA_DIR"
fi
exec bash ./run.sh
