#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
bash start.sh --init-env
if [[ "$(uname -s)" == Darwin ]]; then
  open -e .env
fi
