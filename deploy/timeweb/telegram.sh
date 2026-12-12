#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
cd -- "$root"
flock -n -E 0 "$root/.timeweb-data/telegram.lock" "$root/.timeweb-venv/bin/python" -m scripts.timeweb telegram
