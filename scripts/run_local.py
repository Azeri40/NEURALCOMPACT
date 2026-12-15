"""Start the CompactAI backend (FastAPI) and frontend (Streamlit) locally.

    python scripts/run_local.py            # uses .env / environment (real runs/ under TEAM_DIR)
    python scripts/run_local.py --dev      # DEVELOPMENT fixtures in .compactai_dev/ (labelled, never real results)

Ctrl+C stops only the two processes this script started.
"""

from __future__ import annotations

import argparse
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEV_DIR = ROOT / ".compactai_dev"
REQUIRED = ["fastapi", "uvicorn", "pydantic", "pydantic_settings", "httpx", "streamlit", "plotly", "pandas", "yaml"]


def check_dependencies() -> list[str]:
    import importlib.util

    return [name for name in REQUIRED if importlib.util.find_spec(name) is None]


def port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) != 0


def wait_healthy(url: str, process: subprocess.Popen, timeout_s: float) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False
        try:
            if httpx.get(f"{url}/health", timeout=1.0).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return False


def prepare_dev_environment() -> Path:
    sys.path.insert(0, str(ROOT))
    from tests.fixtures.dev_runs import make_dev_environment

    if not (DEV_DIR / "runs").is_dir():
        print(f"Creating DEVELOPMENT / TEST FIXTURE data in {DEV_DIR.name}/ (not research results)")
        make_dev_environment(DEV_DIR)
    return DEV_DIR


def stop(process: subprocess.Popen | None, name: str) -> None:
    if process is None or process.poll() is not None:
        return
    print(f"Stopping {name} (pid {process.pid})")
    if os.name == "nt":
        process.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dev", action="store_true", help="use labelled development fixtures and the development agent adapter")
    parser.add_argument("--api-port", type=int, default=int(os.environ.get("API_PORT", "8000")))
    parser.add_argument("--ui-port", type=int, default=8501)
    parser.add_argument("--health-timeout", type=float, default=30.0)
    parser.add_argument("--no-ui", action="store_true", help="start only the backend")
    args = parser.parse_args(argv)

    missing = check_dependencies()
    if missing:
        print(f"Missing packages: {', '.join(missing)}. Run: python -m pip install -r requirements-ali.txt")
        return 2
    host = "127.0.0.1"  # local only; a shared deployment must set API_HOST and API_TOKEN explicitly
    for port in (args.api_port, *(() if args.no_ui else (args.ui_port,))):
        if not port_free(host, port):
            print(f"Port {port} is already in use. Choose another with --api-port/--ui-port.")
            return 2

    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    if args.dev:
        env.update({"COMPACTAI_MODE": "development", "TEAM_DIR": str(prepare_dev_environment()), "AGENT_MODE": "dev"})
    api_url = f"http://{host}:{args.api_port}"
    env["API_BASE_URL"] = api_url
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0

    backend = frontend = None
    try:
        backend = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", host, "--port", str(args.api_port)],
            cwd=ROOT, env=env, creationflags=flags,
        )
        if not wait_healthy(api_url, backend, args.health_timeout):
            print(f"Backend did not become healthy within {args.health_timeout:.0f} s (see output above).")
            return 1
        print(f"Backend   {api_url}   (API docs {api_url}/docs)")
        if args.no_ui:
            backend.wait()
            return backend.returncode or 0
        frontend = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", str(ROOT / "frontend" / "app.py"), "--server.address", host,
             "--server.port", str(args.ui_port), "--server.headless", "true"],
            cwd=ROOT, env=env, creationflags=flags,
        )
        print(f"Frontend  http://{host}:{args.ui_port}   (replay: http://{host}:{args.ui_port}/?replay=<run_id>)")
        print("Press Ctrl+C to stop both.")
        while True:
            for proc, name in ((backend, "backend"), (frontend, "frontend")):
                if proc.poll() is not None:
                    print(f"The {name} exited with code {proc.returncode}.")
                    return proc.returncode or 1
            time.sleep(1)
    except KeyboardInterrupt:
        return 0
    finally:
        stop(frontend, "frontend")
        stop(backend, "backend")


if __name__ == "__main__":
    raise SystemExit(main())
