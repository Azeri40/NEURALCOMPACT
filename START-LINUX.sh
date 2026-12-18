#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")"
trap 'echo "Setup failed. See START_HERE.md. Run this launcher again to retry."; if [[ -t 0 ]]; then read -rp "Press Enter to close." || true; fi' ERR
export PATH="$HOME/.local/bin:$PATH" PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
if [[ $(uname -m) != x86_64 ]]; then
  echo "Use the Docker launcher on non-x86 systems."
  exit 1
fi
missing=()
for command in python3 curl gcc ngspice zstd; do
  if ! command -v "$command" >/dev/null; then missing+=("$command"); fi
done
if ! python3 -c 'import venv,ensurepip' &>/dev/null; then missing+=(python3-venv); fi
if (( ${#missing[@]} )); then
  if ! command -v apt-get >/dev/null; then
    echo "Install ${missing[*]} or use Docker. Automatic package setup supports Ubuntu and Debian."
    exit 1
  fi
  echo "Installing required system packages with apt: ${missing[*]}"
  sudo apt-get update
  sudo apt-get install --no-remove -y "${missing[@]}" libgomp1 libzstd1 libtinfo6
fi
python3 -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ required. Use Docker on older distributions."'
if [[ ! -x .nc-env/bin/python ]]; then python3 -m venv .nc-env; fi
py=.nc-env/bin/python
if [[ ! -f .nc-env/.ready || setup/requirements.txt -nt .nc-env/.ready ]] || ! "$py" -c 'import torch,numpy,fastapi,uvicorn,scipy,sklearn,matplotlib,httpx' 2>/dev/null; then
  "$py" -m pip install --disable-pip-version-check 'torch>=2.6,<3' --index-url https://download.pytorch.org/whl/cpu
  "$py" -m pip install --disable-pip-version-check -r setup/requirements.txt
  "$py" -m pip check
  touch .nc-env/.ready
fi
"$py" -u setup/launch.py "$@"
