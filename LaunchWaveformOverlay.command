#!/bin/zsh
set -euo pipefail

cd "$(dirname "$0")"

if [[ -x ".venv/bin/python" ]]; then
  exec ".venv/bin/python" "WaveformOverlayLauncher.py"
fi

exec python3 "WaveformOverlayLauncher.py"