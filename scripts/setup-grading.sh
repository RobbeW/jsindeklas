#!/bin/sh
# Maak of herstel de lokale Python-omgeving voor de nakijkworkflow (Python 3.11+).
set -eu
cd "$(dirname "$0")/.."
PY=""
for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    PY="$candidate"; break
  fi
done
[ -n "$PY" ] || { echo "Geen Python 3.11 of nieuwer gevonden." >&2; exit 1; }
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r grading/requirements.txt
.venv/bin/python -m grading --help >/dev/null
echo "Klaar: gebruik .venv/bin/python -m grading (Python $(.venv/bin/python -c 'import platform; print(platform.python_version())'))."
