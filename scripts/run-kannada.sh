#!/usr/bin/env bash
# Quick-start with the Gemini Developer API.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v python3 >/dev/null || { printf 'Install Python 3.11 or later first.\n' >&2; exit 1; }
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,11) else "Python 3.11 or later is required")'
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip --disable-pip-version-check install -r requirements.txt
if [[ -z "${GEMINI_API_KEY:-${GOOGLE_API_KEY:-}}" ]]; then
  printf 'Gemini API key (input is hidden): '
  IFS= read -rs GEMINI_API_KEY
  printf '\n'
  if [[ -z "$GEMINI_API_KEY" ]]; then
    printf 'Enter a Gemini API key to start.\n' >&2
    exit 1
  fi
  export GEMINI_API_KEY
fi
bash scripts/build-frontend.sh
export GEMINI_BACKEND=developer
printf 'Open http://127.0.0.1:8677 in Chrome.\n'
exec .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8677
