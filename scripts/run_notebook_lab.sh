#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/.venv/bin:$HOME/.local/bin:$PATH"
if [[ ! -f dist/index.html || "${1:-}" == "--build" ]]; then
    if [[ ! -x node_modules/.bin/vite ]]; then npm ci; fi
    npm run build
fi
if ! compgen -G 'runs/notebooks/*/record.json' >/dev/null; then
    python3 -m backend.lab.jobs
fi
python3 -m backend.knowledge.search
exec python3 -m uvicorn backend.lab.app:app --host 127.0.0.1 --port 3000
