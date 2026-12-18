#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker info >/dev/null
docker build --platform linux/amd64 -t neuralcompact-team17:lab ./setup
port="${NC_PORT:-3027}"
url=http://127.0.0.1:$port
echo "Installing tools and checking Gemma. The website will open at $url/devices"
cid=$(docker run --platform linux/amd64 -d --rm -p "127.0.0.1:$port:3000" --mount "type=bind,source=$PWD,target=/lab" --mount type=volume,source=nc-team17-cache,target=/state neuralcompact-team17:lab)
trap 'docker stop "$cid" >/dev/null 2>&1 || true' EXIT
trap 'exit 130' INT TERM
docker logs -f "$cid" &
while ! curl -fsS "$url/api/fizi/status" 2>/dev/null | grep -Eq '"available": *true'; do
  if [[ "$(docker inspect -f '{{.State.Running}}' "$cid" 2>/dev/null || true)" != true ]]; then
    echo "Startup failed. Read the log above and retry."
    exit 1
  fi
  sleep 3
done
if [[ "$(uname)" == Darwin ]]; then open "$url/devices"; else echo "Open $url/devices"; fi
wait
