"""Server-side: write trusted SHA-256 manifests for run artifacts.

Run on the GPU server inside JupyterLab (CPU only, no GPU, reads runs/ only)::

    python scripts/make_backup_manifest.py --team-dir /data/teams/team17

It never modifies ``runs/``; manifests go to ``<TEAM_DIR>/backups/manifests/``.
An existing manifest is rewritten only when a file's size or mtime changed.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from backup_common import (
    MANIFEST_DIR,
    MANIFEST_SCHEMA_VERSION,
    atomic_write_json,
    sha256_file,
    should_back_up,
    utc_now,
)

from backend.app.schemas import is_valid_run_id


def collect_files(run_dir: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for current, dirs, names in os.walk(run_dir, followlinks=False):
        here = Path(current)
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (here / d).is_symlink()]
        for name in names:
            path = here / name
            if name.startswith(".") or path.is_symlink() or name.endswith((".part", ".tmp")):
                continue
            rel = path.relative_to(run_dir).as_posix()
            if should_back_up(rel):
                files[rel] = path
    return files


def build_manifest(team_dir: Path, run_id: str, previous: dict | None = None) -> dict:
    run_dir = team_dir / "runs" / run_id
    old = (previous or {}).get("files", {})
    entries = {}
    for rel, path in sorted(collect_files(run_dir).items()):
        stat = path.stat()
        cached = old.get(rel)
        if cached and cached.get("size") == stat.st_size and cached.get("mtime_ns") == stat.st_mtime_ns:
            entries[rel] = cached
            continue
        entries[rel] = {"sha256": sha256_file(path), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
    return {"schema_version": MANIFEST_SCHEMA_VERSION, "run_id": run_id, "generated_at": utc_now(), "files": entries}


def make_manifests(team_dir: Path) -> list[Path]:
    runs = team_dir / "runs"
    out_dir = team_dir / MANIFEST_DIR
    written = []
    if not runs.is_dir():
        return written
    for run_dir in sorted(p for p in runs.iterdir() if p.is_dir() and not p.is_symlink()):
        if not is_valid_run_id(run_dir.name):
            continue
        target = out_dir / f"{run_dir.name}.json"
        previous = json.loads(target.read_text(encoding="utf-8")) if target.exists() else None
        manifest = build_manifest(team_dir, run_dir.name, previous)
        if previous and previous.get("files") == manifest["files"]:
            continue
        atomic_write_json(target, manifest)
        written.append(target)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--team-dir", type=Path, default=Path(os.environ.get("COMPACTAI_TEAM_DIR", os.environ.get("TEAM_DIR", "."))))
    args = parser.parse_args(argv)
    written = make_manifests(args.team_dir.resolve())
    print(f"{len(written)} manifest(s) written to {MANIFEST_DIR}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
