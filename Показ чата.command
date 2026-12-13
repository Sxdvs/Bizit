#!/bin/bash
set -e
cd "$(dirname "$0")"
bash start.sh --setup
exec .venv/bin/python -m scripts.direct_demo
