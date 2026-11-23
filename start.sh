#!/bin/sh
# LoRA Dataset Studio launcher for Linux and macOS: the counterpart of start.bat.
#
#   ./start.sh
#
# It picks a Python 3.11 or newer from PATH (3.12 or 3.11 preferred), builds
# .venv next to this file, installs backend/requirements.txt and starts the app
# under backend/supervise.py, so "Update & restart" and plugin changes relaunch
# it by themselves. Nothing is installed system-wide and no Python is downloaded.
#
# Optional environment:
#   LDS_PORT=5060         listen on another port (default 5050)
#   LDS_OPEN_BROWSER=0    never open a browser tab (default: only on a desktop)
#   LDS_SUPERVISE=0       run backend/run.py directly, without the supervisor
set -u
CDPATH= cd -- "$(dirname -- "$0")" || exit 1

# pip reads requirements*.txt as UTF-8 whatever the locale, as in start.bat.
PYTHONUTF8=1
export PYTHONUTF8

# probe <interpreter> <python expression>: true when that interpreter runs and
# the expression holds.
probe() {
  "$1" -c "import sys; sys.exit(0 if ($2) else 1)" >/dev/null 2>&1
}
IN_WINDOW='(3, 11) <= sys.version_info[:2] <= (3, 12)'
AT_LEAST='sys.version_info[:2] >= (3, 11)'
CORE_IMPORTS='import flask, werkzeug, sqlalchemy, PIL.Image'

# --- Pick a CPython 3.11-3.12. The core needs 3.11 or newer (Pillow 13 and
#     filelock 4.2), and the OPTIONAL ML extras -- insightface / numpy<2 /
#     onnxruntime -- publish no wheels for 3.13+. An exact 3.12 or 3.11 is
#     therefore preferred over whatever "python3" happens to be.
PY=""
PY_SUPPORTED=1
for candidate in python3.12 python3.11 python3 python; do
  if [ -z "$PY" ] && command -v "$candidate" >/dev/null 2>&1 && probe "$candidate" "$IN_WINDOW"; then
    PY=$candidate
  fi
done

# Nothing in that window: any Python 3.11 or newer still runs the CORE app; the
# optional ML extras just won't install on 3.13+.
if [ -z "$PY" ]; then
  PY_SUPPORTED=0
  for candidate in python3 python python3.14 python3.13; do
    if [ -z "$PY" ] && command -v "$candidate" >/dev/null 2>&1 && probe "$candidate" "$AT_LEAST"; then
      PY=$candidate
    fi
  done
  if [ -n "$PY" ]; then
    echo "[!] No CPython 3.11-3.12 found on PATH. The core app can still run on $PY,"
    echo "    but the OPTIONAL ML extras -- face-similarity scoring and background"
    echo "    masks -- won't install. Install Python 3.12 to get them."
    echo
  fi
fi

# No Python 3.11+ anywhere: there is nothing to build a venv on, stop and say so.
if [ -z "$PY" ]; then
  echo "[!] Python 3.11 or newer is required (3.12 recommended) and none was found on PATH."
  for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
      found=$("$candidate" -c 'import platform; print(platform.python_version())' 2>/dev/null)
      if [ -n "$found" ]; then
        echo "    $candidate is Python $found, which is too old."
      fi
    fi
  done
  echo "    Install Python 3.12 with your package manager, for example:"
  echo "      Debian / Ubuntu:  sudo apt install python3.12 python3.12-venv"
  echo "      Fedora:           sudo dnf install python3.12"
  echo "      macOS:            brew install python@3.12"
  echo "    or from https://www.python.org/downloads/ -- then run ./start.sh again."
  exit 1
fi

VPY=.venv/bin/python

# --- Ensure .venv exists AND runs a supported Python; rebuild it otherwise.
#     A venv older than 3.11 cannot run this version at all, and one whose
#     interpreter is gone (a distribution upgrade removed it) cannot run anything.
#     Rebuild when that helps: onto 3.11-3.12, or off a pre-3.11 venv onto the
#     3.11+ fallback found above -- rebuilding a 3.14 venv on 3.14 gains nothing.
REBUILD=0
VENV_BAD=0
VENV_OLD=0
if [ ! -x "$VPY" ]; then
  REBUILD=1
else
  probe "$VPY" "$IN_WINDOW" || VENV_BAD=1
  probe "$VPY" "$AT_LEAST" || VENV_OLD=1
fi
if [ "$VENV_BAD" = 1 ] && [ "$PY_SUPPORTED" = 1 ]; then
  echo "[i] Existing .venv is not on Python 3.11-3.12 -- rebuilding it."
  REBUILD=1
fi
if [ "$VENV_OLD" = 1 ] && [ "$PY_SUPPORTED" = 0 ]; then
  echo "[i] Existing .venv runs a Python older than 3.11, which this version needs -- rebuilding it on $PY."
  REBUILD=1
fi
if [ "$VENV_BAD" = 1 ] && [ "$VENV_OLD" = 0 ] && [ "$PY_SUPPORTED" = 0 ]; then
  echo "[!] .venv runs an unsupported Python and no CPython 3.11-3.12 is installed."
  echo "    Core features work; ML extras stay unavailable until you install 3.12."
fi

# --- Health check: a .venv can exist on a supported Python and still be broken
#     (an interrupted install, an extra that clobbered a core dependency), and
#     `pip -r` below cannot repair a package it still thinks is satisfied. If an
#     existing venv cannot import the core stack, rebuild it from scratch.
if [ "$REBUILD" = 0 ] && [ "$PY_SUPPORTED" = 1 ]; then
  if ! "$VPY" -c "$CORE_IMPORTS" >/dev/null 2>&1; then
    echo "[i] Existing .venv is present but its core packages won't import -- rebuilding it."
    REBUILD=1
  fi
fi

# --- Replace a venv without losing the last usable one: the old folder is set
#     aside whole as .venv-previous, the new one is built in its place, and a
#     failure below puts the old one back. A .venv-previous already there means an
#     earlier rebuild stopped half-way: it holds the last usable environment, so
#     only the unfinished .venv goes.
SET_ASIDE=0
if [ "$REBUILD" = 1 ]; then
  if [ -e .venv ]; then
    if [ -e .venv-previous ]; then
      rm -rf .venv
    elif ! mv .venv .venv-previous; then
      echo "[!] The old .venv could not be set aside, so it was left as it is."
      echo "    Close LoRA Dataset Studio if it is running, then run ./start.sh again."
      exit 1
    fi
  fi
  if [ -d .venv-previous ]; then
    SET_ASIDE=1
  fi
fi

restore_previous() {
  if [ "$SET_ASIDE" = 1 ] && [ -d .venv-previous ]; then
    rm -rf .venv
    if mv .venv-previous .venv; then
      echo "    The previous .venv was put back unchanged."
    else
      echo "[!] .venv-previous could not be renamed back to .venv; it is kept as it is."
    fi
  fi
}

NEW_VENV=0
if [ ! -x "$VPY" ]; then
  echo "[i] Creating .venv with $PY..."
  if ! "$PY" -m venv .venv; then
    echo
    echo "[!] Could not create .venv with $PY -- see the messages above."
    echo "    On Debian and Ubuntu the venv module is a separate package:"
    echo "      sudo apt install python3-venv   (or python3.12-venv for that version)"
    rm -rf .venv
    restore_previous
    exit 1
  fi
  NEW_VENV=1
fi

if [ "$NEW_VENV" = 1 ]; then
  echo "[i] Installing the core requirements (about a minute the first time)..."
fi
if ! "$VPY" -m pip install -q -r backend/requirements.txt; then
  echo
  echo "[!] Installing the backend requirements failed -- see the pip messages above."
  restore_previous
  exit 1
fi
if [ -d .venv-previous ] && [ -x "$VPY" ] && [ -f .venv/pyvenv.cfg ]; then
  rm -rf .venv-previous
fi

if [ ! -f frontend/dist/index.html ]; then
  echo "frontend/dist is missing -- this repo ships it prebuilt. Run: cd frontend && npm install && npm run build"
  exit 1
fi

# Port 5000 is a frequent collision (macOS AirPlay, another local Flask app).
# Use 5050 by default; backend/run.py advances automatically if it is occupied.
LDS_PORT=${LDS_PORT:-5050}
export LDS_PORT

# A browser tab only where there is a desktop to show it: without one, Python's
# webbrowser module can fall back to a text browser that takes over this terminal.
if [ -z "${LDS_OPEN_BROWSER:-}" ]; then
  if [ "$(uname -s)" = Darwin ] || [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ]; then
    LDS_OPEN_BROWSER=1
  else
    LDS_OPEN_BROWSER=0
  fi
fi
export LDS_OPEN_BROWSER

# exec, not a child process: Ctrl+C and a service manager's stop signal reach
# Python directly, and no shell is left reading this file when an update rewrites
# it. The supervisor brings the app back after a native crash and after an in-app
# restart, and gives up after a few deaths in a row. LDS_SUPERVISE=0 opts out.
if [ "${LDS_SUPERVISE:-1}" = 0 ]; then
  exec "$VPY" backend/run.py
fi
exec "$VPY" backend/supervise.py
