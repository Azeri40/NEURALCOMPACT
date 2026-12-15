"""Shared pieces of the off-server backup system (PDF §10.12).

Hash manifests
--------------
Runs are write-once (rule R7), so the trusted source hashes are written *outside*
``runs/`` by ``scripts/make_backup_manifest.py``, which runs on the GPU server
(CPU only, inside JupyterLab) next to the data::

    <TEAM_DIR>/backups/manifests/<run_id>.json
    {"schema_version": 1, "run_id": "...", "generated_at": "...",
     "files": {"metrics.jsonl": {"sha256": "...", "size": 1234}, ...}}

The laptop compares its downloaded bytes against these hashes. A file without a
manifest entry is *unverified* (only the local hash is known), never *verified*.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.exceptions import UnsafePathError
from backend.app.schemas import is_valid_run_id
from backend.app.security import redact_text, validate_relative_path

MANIFEST_DIR = "backups/manifests"
MANIFEST_SCHEMA_VERSION = 1
LOG_NAME = "backup_log.csv"
LOG_COLUMNS = ["timestamp", "run_id", "artifact_path", "file_size", "source_sha256", "destination_sha256", "verification_status", "error_message"]

VERIFIED = "verified"
UNVERIFIED = "unverified"
FAILED = "failed"
SKIPPED = "skipped_up_to_date"
DRY_RUN = "dry_run"


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(chunk):
            digest.update(block)
    return digest.hexdigest()


def should_back_up(relative: str) -> bool:
    """All run artifacts except checkpoints other than ``best.pt`` (PDF §10.12)."""
    parts = PurePosixPath(relative).parts
    if parts and parts[0] == "checkpoints":
        return relative == "checkpoints/best.pt"
    return True


def safe_run_relative(run_id: str, relative: str) -> PurePosixPath:
    """Validate a remote run id and file path before it becomes a local path."""
    if not is_valid_run_id(run_id):
        raise UnsafePathError(f"Unsafe run id from server: {run_id!r}")
    return validate_relative_path(relative)


def local_target(dest: Path, run_id: str, relative: str) -> Path:
    rel = safe_run_relative(run_id, relative)
    root = (dest / "runs").resolve()
    target = (root / run_id / Path(*rel.parts)).resolve()
    if root not in target.parents:
        raise UnsafePathError("Backup target escapes the destination directory.")
    return target


@dataclass
class LogRow:
    run_id: str
    artifact_path: str
    file_size: int | None
    source_sha256: str | None
    destination_sha256: str | None
    verification_status: str
    error_message: str = ""
    timestamp: str = field(default_factory=utc_now)

    def as_csv(self) -> dict[str, str]:
        return {
            "timestamp": self.timestamp, "run_id": self.run_id, "artifact_path": self.artifact_path,
            "file_size": "" if self.file_size is None else str(self.file_size),
            "source_sha256": self.source_sha256 or "", "destination_sha256": self.destination_sha256 or "",
            "verification_status": self.verification_status, "error_message": redact_text(self.error_message)[:500],
        }


def append_log(dest: Path, rows: list[LogRow]) -> Path:
    path = dest / LOG_NAME
    new = not path.exists()
    dest.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=LOG_COLUMNS)
        if new:
            writer.writeheader()
        for row in rows:
            writer.writerow(row.as_csv())
    return path


def read_log(dest: Path) -> list[dict[str, str]]:
    path = dest / LOG_NAME
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)
