#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/Applications/Docker.app/Contents/Resources/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v docker >/dev/null; then
  echo "Install Docker Desktop first, open it, then run this launcher again."
  open https://www.docker.com/products/docker-desktop/
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  open -a Docker
  for i in {1..90}; do
    if docker info >/dev/null 2>&1; then break; fi
    sleep 2
  done
fi
exec bash setup/docker.sh
