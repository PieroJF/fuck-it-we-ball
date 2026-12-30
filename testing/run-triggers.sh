#!/usr/bin/env bash
# run-triggers.sh [model=sonnet] [--held-out | <cases.tsv>]
# The default is the historical eight phrases. The skill description is the system prompt input.
# FIWB_CLI_TIMEOUT_SECONDS bounds each CLI process and defaults to 300 seconds.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 -B "$DIR/harness.py" triggers "$@"
