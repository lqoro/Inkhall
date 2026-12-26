#!/bin/bash
# One-time setup on macOS. Safe to re-run.
#   ./install.sh              speech tools + Python env
#   ./install.sh --menubar    also add the menu bar helper: one shortcut (⌘L)
#                             starts/stops a recording without opening Inkhall
set -euo pipefail
cd "$(dirname "$0")"

if [ "$(uname)" != "Darwin" ]; then
  echo "This script is for macOS. On Windows/Linux see README: 'Windows and Linux (experimental)'."
  exit 1
fi
if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew is needed first: https://brew.sh (then run this script again)."
  exit 1
fi

echo "==> Installing whisper.cpp, ffmpeg and Python 3.12 (Homebrew)"
brew install whisper-cpp ffmpeg python@3.12

PY="$(brew --prefix python@3.12)/bin/python3.12"
if [ ! -x .venv/bin/python ]; then
  echo "==> Creating the Python environment (.venv)"
  "$PY" -m venv .venv
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt

WANT_MENUBAR=0
for arg in "$@"; do
  case "$arg" in
    --menubar) WANT_MENUBAR=1 ;;
  esac
done


if [ "$WANT_MENUBAR" = 1 ]; then
  echo "==> Building the menu bar helper (starts at login; remove with: .venv/bin/python -m lectern.menubar uninstall)"
  .venv/bin/python -m lectern.menubar install
fi

chmod +x Inkhall.command Inkhall-on-Phone.command
echo
echo "Done. Start Inkhall with:  ./Inkhall.command"
echo "First launch: open Settings (⚙) and download the speech model it recommends for this computer."
