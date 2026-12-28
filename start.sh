#!/bin/sh
# Sets up Viva the first time, then opens the dashboard.
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] || python3 -m venv .venv || exit 1
.venv/bin/python -m pip install -q -r requirements.txt
exec .venv/bin/python run.py serve --open
