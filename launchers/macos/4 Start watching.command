#!/bin/zsh
cd "$(dirname "$0")" || exit 1
source venv/bin/activate
caffeinate -i python gate_watch.py watch
echo
echo "Finished. You can close this window."
