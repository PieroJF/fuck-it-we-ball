#!/usr/bin/env bash
# run-arm.sh <red|green> <scenario-file> [reps=3] [model=sonnet]
# Each invocation records input snapshots, runtime metadata and replica outputs in a private directory.
# FIWB_CLI_TIMEOUT_SECONDS bounds each CLI process and defaults to 300 seconds.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 -B "$DIR/harness.py" arm "$@"
