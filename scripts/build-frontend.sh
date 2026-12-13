#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v npm >/dev/null; then
    printf 'Install Node.js 20 or newer with npm to build the A2UI frontend.\n' >&2
    exit 1
fi

lock_hash=$(cksum package-lock.json)
if [[ ! -x node_modules/.bin/esbuild || ! -f node_modules/.chalk-lock ]] ||
   [[ $(cat node_modules/.chalk-lock) != "$lock_hash" ]]; then
    npm ci --no-audit --no-fund
    printf '%s\n' "$lock_hash" > node_modules/.chalk-lock
fi

npm run build
