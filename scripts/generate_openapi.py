"""Regenerate docs/api/openapi.json and openapi.yaml from the FastAPI application.

    python scripts/generate_openapi.py           # write
    python scripts/generate_openapi.py --check   # exit 1 if the committed files are stale
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "api"


def build_schema() -> dict:
    from backend.app.main import create_app
    from backend.app.settings import Settings

    with tempfile.TemporaryDirectory() as tmp:  # schema does not depend on data; use an empty team dir
        app = create_app(Settings(_env_file=None, TEAM_DIR=tmp, COMPACTAI_MODE="local", AGENT_MODE="disabled"))
        return app.openapi()


def render(schema: dict) -> tuple[str, str]:
    as_json = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    as_yaml = yaml.safe_dump(schema, sort_keys=False, allow_unicode=True, width=120)
    return as_json, as_yaml


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    as_json, as_yaml = render(build_schema())
    targets = {OUT / "openapi.json": as_json, OUT / "openapi.yaml": as_yaml}
    if args.check:
        stale = [p.name for p, text in targets.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
        print("OpenAPI documents are up to date." if not stale else f"Stale: {', '.join(stale)} — run scripts/generate_openapi.py")
        return 1 if stale else 0
    OUT.mkdir(parents=True, exist_ok=True)
    for path, text in targets.items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
