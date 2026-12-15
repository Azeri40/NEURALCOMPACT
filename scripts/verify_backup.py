"""Verify a local backup: recompute SHA-256 of backed-up files.

    python scripts/verify_backup.py --dest D:/CompactAI-backup            # every logged file
    python scripts/verify_backup.py --dest D:/CompactAI-backup --sample 3 --remote
        # PDF §8.2 test: 3 random files, compared with the *server-side* manifest

Exit code 0 only if every checked file matches. Results are printed; nothing is modified.
"""

from __future__ import annotations

import argparse
import os
import random
from dataclasses import dataclass
from pathlib import Path

from backup_common import (
    MANIFEST_DIR,
    SKIPPED,
    UNVERIFIED,
    VERIFIED,
    local_target,
    read_log,
    redact_text,
    sha256_file,
)


@dataclass
class Check:
    run_id: str
    path: str
    expected: str | None
    actual: str | None
    status: str  # match | mismatch | missing | no_reference
    reference: str  # "server manifest" | "backup log"


def latest_entries(dest: Path) -> dict[tuple[str, str], dict]:
    """Newest successful log row per file (failed rows never define the expected hash)."""
    latest: dict[tuple[str, str], dict] = {}
    for row in read_log(dest):
        if row["verification_status"] in (VERIFIED, SKIPPED, UNVERIFIED) and row["artifact_path"]:
            latest[(row["run_id"], row["artifact_path"])] = row
    return latest


def verify_backup(dest: Path | str, *, sample: int | None = None, api=None, seed: int | None = None) -> list[Check]:
    dest = Path(dest).expanduser().resolve()
    entries = latest_entries(dest)
    keys = sorted(entries)
    if sample is not None and sample < len(keys):
        keys = random.Random(seed).sample(keys, sample)
    manifests: dict[str, dict] = {}
    checks: list[Check] = []
    for run_id, path in keys:
        row = entries[(run_id, path)]
        if api is not None:
            if run_id not in manifests:
                manifests[run_id] = (api.read_json(MANIFEST_DIR, f"{run_id}.json") or {}).get("files", {})
            expected = (manifests[run_id].get(path) or {}).get("sha256")
            reference = "server manifest"
        else:
            expected = row["source_sha256"] or row["destination_sha256"] or None
            reference = "backup log"
        target = local_target(dest, run_id, path)
        if not target.exists():
            checks.append(Check(run_id, path, expected, None, "missing", reference))
            continue
        actual = sha256_file(target)
        if expected is None:
            status = "no_reference"
        else:
            status = "match" if actual == expected else "mismatch"
        checks.append(Check(run_id, path, expected, actual, status, reference))
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dest", type=Path, default=os.environ.get("BACKUP_DESTINATION"))
    parser.add_argument("--sample", type=int, help="check only N random files")
    parser.add_argument("--remote", action="store_true", help="compare with the server-side manifest (needs COMPACTAI_JUPYTER_URL/TOKEN)")
    args = parser.parse_args(argv)
    if not args.dest:
        parser.error("--dest or BACKUP_DESTINATION is required")
    api = None
    if args.remote:
        from pull_backup import JupyterContents

        base = os.environ.get("COMPACTAI_JUPYTER_URL")
        if not base:
            print("COMPACTAI_JUPYTER_URL is not set.")
            return 2
        api = JupyterContents(base, os.environ.get("COMPACTAI_JUPYTER_TOKEN"), team_path=os.environ.get("COMPACTAI_REMOTE_TEAM_PATH", ""))
    try:
        checks = verify_backup(args.dest, sample=args.sample, api=api)
    except RuntimeError as exc:  # BackupError from the remote manifest read
        print(f"Remote check failed: {redact_text(str(exc))}")
        return 2
    bad = [c for c in checks if c.status != "match"]
    for c in checks:
        print(f"{c.status.upper():12} {c.run_id}/{c.path}  ({c.reference})")
    print(f"{len(checks)} checked, {len(checks) - len(bad)} match, {len(bad)} problem(s)")
    return 0 if checks and not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
