#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
if [ "$#" -lt 1 ]; then echo "Uso: $0 host [puerto] [config.json] [--verbose]" >&2; exit 2; fi
host=$1; port=${2:-9000}; config=${3:-examples/com2tcp.debian.json}
if [ "$#" -ge 3 ]; then shift 3; else set --; fi
exec "${PYTHON:-.venv/bin/python}" com2tcp.py --ip "$host" --port "$port" --config "$config" "$@"
