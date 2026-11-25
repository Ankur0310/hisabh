#!/bin/bash
# Run the project_2 app on the private ledger preview data, next to project_1 (which uses port 8765).
#   ./tools/dev/run_preview.sh        then open http://127.0.0.1:8766  (same PIN as project_1)
cd "$(dirname "$0")/../.."
export PFOS_DATA_DIR="${PFOS_DATA_DIR:-$PWD/private/pfos-data}"
export PFOS_PORT="${PFOS_PORT:-8766}"
exec ./run.sh
