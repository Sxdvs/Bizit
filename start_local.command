#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ "$#" -eq 0 ]; then
  exec bash BizIT.command
fi
exec bash start.sh "$@"
