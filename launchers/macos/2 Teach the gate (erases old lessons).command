#!/bin/zsh
cd "$(dirname "$0")" || exit 1
source venv/bin/activate
python gate_watch.py setup
echo
echo "Finished. You can close this window."
