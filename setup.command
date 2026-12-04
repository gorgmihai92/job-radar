#!/bin/bash
# Job Radar: double-click to install (first time) and open. Safe to run again any time, also after moving the folder.
cd "$(dirname "$0")" || exit 1
echo "Job Radar"
PY=""
for c in python3.14 python3.13 python3.12 python3.11 python3; do
  p="$(command -v "$c" 2>/dev/null)" || continue
  # /usr/bin/python3 is a stub on a Mac without developer tools: running it pops an install dialog. Skip it then.
  if [ "$p" = "/usr/bin/python3" ] && ! xcode-select -p >/dev/null 2>&1; then continue; fi
  if "$p" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then PY="$p"; break; fi
done
if [ -z "$PY" ]; then
  echo "Job Radar needs Python 3.11 or newer. Install it from https://www.python.org/downloads/ (the big yellow button),"
  echo "then double-click this file again. If macOS offers to install 'developer tools', press Cancel: they are not needed."
  open "https://www.python.org/downloads/" 2>/dev/null
  read -r -p "Press Enter to close." _; exit 1
fi
# (re)install when there is no working install for THIS folder (first run, or the folder was moved or renamed)
if ! .venv/bin/python -P -c 'import os, sys, anthropic, truststore, radar; sys.exit(0 if os.path.dirname(os.path.dirname(os.path.abspath(radar.__file__))) == os.getcwd() else 1)' 2>/dev/null; then
  echo "Installing (one time, about a minute)…"
  rm -rf .venv
  "$PY" -m venv .venv && .venv/bin/pip install -q -e . || { echo "Install failed (see above)."; read -r -p "Press Enter to close." _; exit 1; }
fi
# the privacy guard: git refuses any commit or push with someone's profile data (radar/guard.py)
if xcode-select -p >/dev/null 2>&1; then
  if [ -d .git ]; then git config core.hooksPath .githooks 2>/dev/null; fi
  # the privacy guard of any other clone on this Mac must know these profiles too (a zip copy included)
  git config --global --get-all jobradar.profiles 2>/dev/null | grep -qxF "$PWD/profiles" \
    || git config --global --add jobradar.profiles "$PWD/profiles" 2>/dev/null
fi
case "$PWD/" in
  "$HOME/Documents/"*|"$HOME/Desktop/"*|"$HOME/Downloads/"*|"$HOME/Library/Mobile Documents/"*|"$HOME/Library/CloudStorage/"*)
    echo ""
    echo "Note: this folder is inside Documents, Desktop, Downloads or iCloud. macOS does not let background jobs open those,"
    echo "so the daily search and the background page cannot run from here. Move the Job Radar folder (for example to a"
    echo "'Developer' folder in your home folder) and double-click setup.command again. The page still opens from this window."
    echo "" ;;
esac
if [ ! -d "/Applications/Google Chrome.app" ]; then
  echo "Note: résumés and letters are made as PDFs with Google Chrome; without it you get pages to print to PDF yourself."
fi
echo "Opening Job Radar in your browser. Keep this window open while you set up (at the end you can choose to run it in the background)."
exec .venv/bin/python -m radar open
