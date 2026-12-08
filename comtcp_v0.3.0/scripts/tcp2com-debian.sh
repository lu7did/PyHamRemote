#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
port=${1:-9000}; config=${2:-examples/tcp2com.debian.json}
if [ "$#" -ge 2 ]; then shift 2; else set --; fi
exec "${PYTHON:-.venv/bin/python}" tcp2com.py --port "$port" --config "$config" "$@"
