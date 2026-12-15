"""Pull run artifacts from the GPU server to this laptop (PDF §8.2 step 8, §10.12).

    python scripts/pull_backup.py --dest D:/CompactAI-backup            # incremental
    python scripts/pull_backup.py --dest D:/CompactAI-backup --since 2026-12-01
    python scripts/pull_backup.py --dest D:/CompactAI-backup --dry-run

Configuration (environment or .env, never on the command line):
    COMPACTAI_JUPYTER_URL    e.g. http://<server>:8080/team17   (no token in the URL)
    COMPACTAI_JUPYTER_TOKEN  the team workspace token (sent as an Authorization header)
    COMPACTAI_REMOTE_TEAM_PATH  path of the team dir relative to the Jupyter root (default "")
    BACKUP_DESTINATION       default --dest

Guarantees:
* read-only on the server: only GET requests to the Jupyter Contents/Files API;
* only ``runs/`` and ``backups/manifests/`` are listed (no unrelated team directories);
* checkpoints except ``best.pt`` are skipped;
* downloads stream into ``<file>.part`` and resume with HTTP Range when possible;
* a file is *verified* only if its SHA-256 equals the server-side manifest hash;
  a verified backup is never replaced by bytes that fail verification;
* the token never appears in logs, errors or backup_log.csv.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import httpx
from backup_common import (
    DRY_RUN,
    FAILED,
    MANIFEST_DIR,
    SKIPPED,
    UNVERIFIED,
    VERIFIED,
    LogRow,
    append_log,
    atomic_write_json,
    local_target,
    read_log,
    redact_text,
    sha256_file,
    should_back_up,
)

from backend.app.exceptions import UnsafePathError
from backend.app.schemas import is_valid_run_id

log = logging.getLogger("compactai.backup")
MAX_FILE_BYTES = 4 * 1024**3
MAX_LISTING_DEPTH = 6


class BackupError(RuntimeError):
    pass


@dataclass
class RemoteFile:
    run_id: str
    relative: str  # inside the run directory
    remote_path: str  # relative to the Jupyter root
    size: int | None
    last_modified: datetime | None


@dataclass
class BackupReport:
    rows: list[LogRow] = field(default_factory=list)
    runs: set[str] = field(default_factory=set)

    def count(self, status: str) -> int:
        return sum(r.verification_status == status for r in self.rows)

    @property
    def ok(self) -> bool:
        return self.count(FAILED) == 0

    def summary(self) -> str:
        return (f"{len(self.runs)} run(s): {self.count(VERIFIED)} verified, {self.count(UNVERIFIED)} unverified, "
                f"{self.count(SKIPPED)} up to date, {self.count(FAILED)} failed, {self.count(DRY_RUN)} planned (dry run)")


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _since(value: datetime | str | None) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value if value is None or value.tzinfo else value.replace(tzinfo=UTC)
    parsed = _parse_time(value)
    if parsed is None:
        raise ValueError(f"Invalid --since value: {value!r} (use YYYY-MM-DD or ISO-8601)")
    return parsed


class JupyterContents:
    """Minimal read-only client for the Jupyter Server Contents and Files APIs."""

    def __init__(self, base_url: str, token: str | None, *, team_path: str = "", timeout: float = 30.0, retries: int = 3,
                 transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
        headers = {"Authorization": f"token {token}"} if token else {}
        self.http = httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport, follow_redirects=False)
        self.team_path = team_path.strip("/")
        self.retries = retries
        self.sleep = sleep

    def _path(self, *parts: str) -> str:
        joined = "/".join(p.strip("/") for p in (self.team_path, *parts) if p)
        return quote(joined, safe="/")

    def _get(self, url: str, **kwargs) -> httpx.Response:
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                response = self.http.get(url, **kwargs)
                if response.status_code in (429, 502, 503, 504):
                    raise httpx.HTTPStatusError("server busy", request=response.request, response=response)
                return response
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last = exc
                self.sleep(min(2**attempt, 30))
        raise BackupError(f"GET failed after {self.retries} attempts: {type(last).__name__}")

    def list_dir(self, *parts: str) -> list[dict] | None:
        response = self._get(f"/api/contents/{self._path(*parts)}", params={"content": 1})
        if response.status_code == 404:
            return None
        if response.status_code in (401, 403):
            raise BackupError(f"Jupyter server rejected the token (HTTP {response.status_code}).")
        if response.status_code != 200:
            raise BackupError(f"Listing failed with HTTP {response.status_code}.")
        body = response.json()
        if body.get("type") != "directory":
            raise BackupError("Expected a directory listing.")
        return body.get("content") or []

    def read_json(self, *parts: str, max_bytes: int = 8 * 1024**2) -> dict | None:
        response = self._get(f"/files/{self._path(*parts)}")
        if response.status_code == 404:
            return None
        if response.status_code != 200 or len(response.content) > max_bytes:
            raise BackupError(f"Could not read {'/'.join(parts)} (HTTP {response.status_code}).")
        return json.loads(response.content)

    def stream(self, remote_path: str, offset: int = 0):
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        return self.http.stream("GET", f"/files/{quote(remote_path, safe='/')}", headers=headers)


def iter_run_files(api: JupyterContents, run_id: str, since: datetime | None) -> Iterator[RemoteFile]:
    stack: list[tuple[str, int]] = [("", 0)]
    while stack:
        sub, depth = stack.pop()
        entries = api.list_dir("runs", run_id, sub) if sub else api.list_dir("runs", run_id)
        for entry in entries or []:
            name = entry.get("name", "")
            relative = f"{sub}/{name}" if sub else name
            if entry.get("type") == "directory":
                if depth + 1 < MAX_LISTING_DEPTH and not name.startswith("."):
                    stack.append((relative, depth + 1))
                continue
            if name.startswith(".") or name.endswith((".part", ".tmp")) or not should_back_up(relative):
                continue
            modified = _parse_time(entry.get("last_modified"))
            if since and modified and modified < since:
                continue
            remote = "/".join(p for p in (api.team_path, "runs", run_id, relative) if p)
            yield RemoteFile(run_id, relative, remote, entry.get("size"), modified)


def _download(api: JupyterContents, item: RemoteFile, part: Path) -> None:
    """Stream into ``part``; resume with Range if a partial file exists."""
    part.parent.mkdir(parents=True, exist_ok=True)
    offset = part.stat().st_size if part.exists() else 0
    if item.size is not None and offset > item.size:
        part.unlink()
        offset = 0
    for attempt in range(api.retries):
        try:
            with api.stream(item.remote_path, offset) as response:
                if response.status_code == 416:  # already complete
                    return
                if response.status_code == 200 and offset:
                    offset = 0  # server ignored Range: restart
                elif response.status_code not in (200, 206):
                    raise BackupError(f"Download failed with HTTP {response.status_code}.")
                written = offset
                with part.open("ab" if offset else "wb") as handle:
                    for chunk in response.iter_bytes():  # unbuffered: partial data survives an interruption
                        written += len(chunk)
                        if written > MAX_FILE_BYTES:
                            raise BackupError("File exceeds the backup size limit.")
                        handle.write(chunk)
            return
        except httpx.TransportError as exc:
            offset = part.stat().st_size if part.exists() else 0
            if attempt + 1 == api.retries:
                raise BackupError(f"Download interrupted: {type(exc).__name__}") from None
            api.sleep(min(2**attempt, 30))


def _verified_state(dest: Path) -> dict[tuple[str, str], str]:
    """(run_id, path) → source hash of the last *verified* copy, from backup_log.csv."""
    state: dict[tuple[str, str], str] = {}
    for row in read_log(dest):
        if row["verification_status"] in (VERIFIED, SKIPPED) and row["source_sha256"]:
            state[(row["run_id"], row["artifact_path"])] = row["source_sha256"]
    return state


def back_up_file(api: JupyterContents, dest: Path, item: RemoteFile, source_hash: str | None,
                 verified_before: dict[tuple[str, str], str], dry_run: bool) -> LogRow:
    target = local_target(dest, item.run_id, item.relative)
    key = (item.run_id, item.relative)
    if source_hash and target.exists() and verified_before.get(key) == source_hash and sha256_file(target) == source_hash:
        return LogRow(item.run_id, item.relative, target.stat().st_size, source_hash, source_hash, SKIPPED)
    if dry_run:
        return LogRow(item.run_id, item.relative, item.size, source_hash, None, DRY_RUN)
    part = target.with_name(target.name + ".part")
    try:
        _download(api, item, part)
        got = sha256_file(part)
        size = part.stat().st_size
    except (BackupError, OSError) as exc:
        return LogRow(item.run_id, item.relative, item.size, source_hash, None, FAILED, redact_text(str(exc)))
    if source_hash is None:
        if target.exists() and key in verified_before:
            part.unlink()  # keep the previously verified copy; the new bytes cannot be checked
            return LogRow(item.run_id, item.relative, size, None, got, FAILED, "No source hash; previously verified copy kept.")
        os.replace(part, target)
        return LogRow(item.run_id, item.relative, size, None, got, UNVERIFIED, "No server-side manifest hash for this file.")
    if got != source_hash:
        part.unlink()  # corrupt or changed in transit: never replaces an existing backup
        return LogRow(item.run_id, item.relative, size, source_hash, got, FAILED, "SHA-256 mismatch; download discarded.")
    os.replace(part, target)
    return LogRow(item.run_id, item.relative, size, source_hash, got, VERIFIED)


def pull_backup(since: datetime | str | None, dest: Path | str, *, api: JupyterContents | None = None, dry_run: bool = False,
                run_ids: list[str] | None = None) -> BackupReport:
    """Back up ``runs/`` changed since ``since`` (None = everything) into ``dest``."""
    dest = Path(dest).expanduser().resolve()
    since_dt = _since(since)
    if api is None:
        base = os.environ.get("COMPACTAI_JUPYTER_URL")
        if not base:
            raise BackupError("COMPACTAI_JUPYTER_URL is not set.")
        if "token=" in base:
            raise BackupError("Put the token in COMPACTAI_JUPYTER_TOKEN, not in the URL.")
        api = JupyterContents(base, os.environ.get("COMPACTAI_JUPYTER_TOKEN"), team_path=os.environ.get("COMPACTAI_REMOTE_TEAM_PATH", ""))
    report = BackupReport()
    verified_before = _verified_state(dest)
    runs = api.list_dir("runs")
    if runs is None:
        raise BackupError("runs/ not found on the server.")
    for entry in sorted(runs, key=lambda e: e.get("name", "")):
        run_id = entry.get("name", "")
        if entry.get("type") != "directory" or run_id.startswith(".") or (run_ids and run_id not in run_ids):
            continue
        if not is_valid_run_id(run_id):
            report.rows.append(LogRow(run_id[:128], "", None, None, None, FAILED, "Unsafe run id skipped."))
            continue
        try:
            manifest = api.read_json(MANIFEST_DIR, f"{run_id}.json") or {}
        except (BackupError, ValueError) as exc:
            manifest = {}
            log.warning("manifest for %s unreadable: %s", run_id, redact_text(str(exc)))
        hashes = {k: v.get("sha256") for k, v in (manifest.get("files") or {}).items() if isinstance(v, dict)}
        try:
            for item in iter_run_files(api, run_id, since_dt):
                report.runs.add(run_id)
                try:
                    row = back_up_file(api, dest, item, hashes.get(item.relative), verified_before, dry_run)
                except UnsafePathError as exc:
                    row = LogRow(run_id, item.relative[:200], item.size, None, None, FAILED, f"Unsafe remote path: {exc.message}")
                report.rows.append(row)
        except BackupError as exc:
            report.rows.append(LogRow(run_id, "", None, None, None, FAILED, redact_text(str(exc))))
    if not dry_run:
        append_log(dest, report.rows)
        atomic_write_json(dest / "backup_runs" / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json",
                          {"summary": report.summary(), "since": since_dt.isoformat() if since_dt else None,
                           "rows": [r.as_csv() for r in report.rows]})
    return report


def _last_success(dest: Path) -> str | None:
    rows = [r for r in read_log(dest) if r["verification_status"] in (VERIFIED, SKIPPED, UNVERIFIED)]
    return rows[-1]["timestamp"] if rows else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dest", type=Path, default=os.environ.get("BACKUP_DESTINATION"))
    parser.add_argument("--since", help="YYYY-MM-DD or ISO time; default: everything (hash check skips unchanged files)")
    parser.add_argument("--run", action="append", dest="runs", help="limit to this run id (repeatable)")
    parser.add_argument("--dry-run", action="store_true", help="list what would be downloaded; write nothing")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if not args.dest:
        parser.error("--dest or BACKUP_DESTINATION is required")
    try:
        report = pull_backup(args.since, args.dest, dry_run=args.dry_run, run_ids=args.runs)
    except (BackupError, ValueError) as exc:
        print(f"Backup failed: {redact_text(str(exc))}")
        return 2
    print(report.summary())
    for row in report.rows:
        if row.verification_status == FAILED:
            print(f"  FAILED {row.run_id}/{row.artifact_path}: {row.error_message}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
