"""Check that this machine can run Ali's CompactAI components. No GPU is required or probed.

    python scripts/check_environment.py
"""

from __future__ import annotations

import importlib.metadata as md
import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PACKAGES = ["fastapi", "uvicorn", "pydantic", "pydantic-settings", "httpx", "streamlit", "plotly", "pandas", "PyYAML", "matplotlib"]
DEV_PACKAGES = ["pytest", "pytest-cov", "jsonschema", "ruff"]


def line(status: str, label: str, detail: str = "") -> None:
    print(f"[{status:4}] {label}" + (f" — {detail}" if detail else ""))


def main() -> int:
    problems = 0
    ok = sys.version_info >= (3, 10)
    line("OK" if ok else "FAIL", "Python", sys.version.split()[0] + ("" if ok else " (3.10+ required)"))
    problems += not ok
    for name in PACKAGES + DEV_PACKAGES:
        try:
            line("OK", name, md.version(name))
        except md.PackageNotFoundError:
            dev = name in DEV_PACKAGES
            line("WARN" if dev else "FAIL", name, "not installed" + (" (tests only)" if dev else ""))
            problems += not dev

    try:
        from backend.app.settings import Settings

        settings = Settings()
        line("OK", "Configuration", f"mode={settings.mode}, agent={settings.agent_mode}, gateway={settings.gateway_mode}")
    except Exception as exc:  # noqa: BLE001 - report any configuration error
        line("FAIL", "Configuration", f"{type(exc).__name__}: {str(exc).splitlines()[0]}")
        return 1

    for label, path in (("runs/", settings.runs_path), ("device_templates/", settings.templates_path)):
        line("OK" if path.is_dir() else "WARN", label, "found" if path.is_dir() else "missing (results/templates appear once teammates create them)")
    line("OK" if settings.jobs_db.is_file() else "WARN", "jobs.db (Job Gateway ledger)", "found" if settings.jobs_db.is_file() else "missing — job status will show 'unavailable'")

    for port in (settings.api_port, 8501):
        with socket.socket() as sock:
            sock.settimeout(0.5)
            busy = sock.connect_ex(("127.0.0.1", port)) == 0
        line("INFO", f"port {port}", "in use" if busy else "free")

    if settings.agent_mode == "direct":
        try:
            __import__("agent.loop")
            line("OK", "Agent (direct)", "agent.loop importable")
        except ImportError:
            line("WARN", "Agent (direct)", "agent.loop not importable — chat will report 'Agent unavailable'")
    elif settings.agent_mode == "file":
        line("OK" if settings.agent_inbox_dir else "WARN", "Agent (file bridge)", "inbox/outbox configured")
    else:
        line("INFO", "Agent", f"mode={settings.agent_mode}")
    if settings.gateway_mode == "direct":
        try:
            __import__("slurm.gateway")
            line("OK", "Job Gateway", "slurm.gateway importable")
        except ImportError:
            line("WARN", "Job Gateway", "slurm.gateway not importable")
    line("INFO" if os.environ.get("COMPACTAI_JUPYTER_URL") else "WARN", "Backup", "COMPACTAI_JUPYTER_URL " + ("set" if os.environ.get("COMPACTAI_JUPYTER_URL") else "not set"))
    line("INFO" if os.environ.get("COMPACTAI_JUPYTER_TOKEN") else "WARN", "Backup token", "set (value hidden)" if os.environ.get("COMPACTAI_JUPYTER_TOKEN") else "not set")
    print("GPU: not required by the frontend/backend (training runs only through Slurm).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
