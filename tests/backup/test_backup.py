"""Backup system against a fake Jupyter Contents/Files server (httpx MockTransport).

The fake server serves a temporary team directory; no real server or token is used.
"""

from __future__ import annotations

import csv
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import make_backup_manifest
import pull_backup as pb
import verify_backup as vb

TOKEN = "test-token-0123456789abcdef"
RUN = "finfet_n-pcnn_hard-20261201-120000-aaaaaaa"
RUN2 = "finfet_n-mlp-20261202-090000-bbbbbbb"


class FakeJupyter:
    """Serves ``root`` like Jupyter Server. Knobs simulate faults."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.corrupt: set[str] = set()
        self.fail_listing = 0
        self.interrupt_once: set[str] = set()
        self.extra_entries: list[dict] = []
        self.requests: list[httpx.Request] = []
        self.range_requests: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert request.method == "GET", "backup must be read-only"
        if request.headers.get("Authorization") != f"token {TOKEN}":
            return httpx.Response(403)
        path = request.url.path.removeprefix("/team17")  # Jupyter base_url, like the real server
        if path.startswith("/api/contents"):
            if self.fail_listing:
                self.fail_listing -= 1
                raise httpx.ConnectTimeout("timeout", request=request)
            rel = path[len("/api/contents"):].strip("/")
            target = self.root / rel
            if not target.is_dir():
                return httpx.Response(404)
            content = []
            for child in sorted(target.iterdir()):
                stat = child.stat()
                content.append({
                    "name": child.name, "path": f"{rel}/{child.name}".strip("/"),
                    "type": "directory" if child.is_dir() else "file",
                    "size": None if child.is_dir() else stat.st_size,
                    "last_modified": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
                })
            if rel == "runs":
                content += self.extra_entries
            return httpx.Response(200, json={"type": "directory", "content": content})
        if path.startswith("/files/"):
            rel = path[len("/files/"):]
            target = self.root / rel
            if not target.is_file():
                return httpx.Response(404)
            data = target.read_bytes()
            if rel in self.corrupt:
                data = data[:-1] + bytes([data[-1] ^ 0xFF])
            if rel in self.interrupt_once:
                self.interrupt_once.discard(rel)
                return httpx.Response(200, stream=InterruptedStream(data[: len(data) // 2], request))
            rng = request.headers.get("Range")
            if rng:
                self.range_requests.append(rel)
                start = int(rng.split("=")[1].rstrip("-"))
                if start >= len(data):
                    return httpx.Response(416)
                return httpx.Response(206, content=data[start:])
            return httpx.Response(200, content=data)
        return httpx.Response(404)


class InterruptedStream(httpx.SyncByteStream):
    def __init__(self, first: bytes, request: httpx.Request) -> None:
        self.first, self.request = first, request

    def __iter__(self):
        yield self.first
        raise httpx.ReadError("connection reset", request=self.request)


@pytest.fixture()
def server(tmp_path: Path):
    team = tmp_path / "server_team"
    for run_id, extra in ((RUN, b"x" * 5000), (RUN2, b"y" * 100)):
        run = team / "runs" / run_id
        (run / "checkpoints").mkdir(parents=True)
        (run / "figures").mkdir()
        (run / "meta.json").write_text('{"status": "completed"}', encoding="utf-8")
        (run / "metrics.jsonl").write_bytes(extra)
        (run / "figures" / "loss.png").write_bytes(b"\x89PNG" + extra)
        (run / "checkpoints" / "best.pt").write_bytes(b"best")
        (run / "checkpoints" / "last.pt").write_bytes(b"last-should-be-skipped")
    (team / "secrets").mkdir()
    (team / "secrets" / "team17.conf").write_text("PrivateKey = nope", encoding="utf-8")
    make_backup_manifest.make_manifests(team)
    fake = FakeJupyter(team)
    api = pb.JupyterContents("http://jupyter.test/team17", TOKEN, transport=httpx.MockTransport(fake.handler), sleep=lambda s: None)
    return fake, api, team


def statuses(report) -> dict[str, str]:
    return {f"{r.run_id}/{r.artifact_path}": r.verification_status for r in report.rows}


def test_successful_backup_verifies_hashes(server, tmp_path):
    fake, api, team = server
    dest = tmp_path / "backup"
    report = pb.pull_backup(None, dest, api=api)
    st = statuses(report)
    assert st[f"{RUN}/metrics.jsonl"] == "verified"
    assert st[f"{RUN}/checkpoints/best.pt"] == "verified"
    assert f"{RUN}/checkpoints/last.pt" not in st  # only best.pt of checkpoints
    assert (dest / "runs" / RUN / "metrics.jsonl").read_bytes() == (team / "runs" / RUN / "metrics.jsonl").read_bytes()
    assert report.ok
    # Only runs/ and the manifests were touched; the secrets directory never.
    assert not any("secrets" in str(r.url) for r in fake.requests)
    with (dest / "backup_log.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert set(rows[0]) == {"timestamp", "run_id", "artifact_path", "file_size", "source_sha256", "destination_sha256", "verification_status", "error_message"}


def test_incremental_second_run_downloads_nothing(server, tmp_path):
    fake, api, _ = server
    dest = tmp_path / "backup"
    pb.pull_backup(None, dest, api=api)
    fake.requests.clear()
    report = pb.pull_backup(None, dest, api=api)
    assert set(statuses(report).values()) == {"skipped_up_to_date"}
    assert not any("/files/runs/" in r.url.path for r in fake.requests)


def test_since_filters_old_files(server, tmp_path):
    _, api, _ = server
    report = pb.pull_backup("2999-01-01", tmp_path / "backup", api=api)
    assert report.rows == []


def test_hash_mismatch_is_failed_and_never_replaces_verified_copy(server, tmp_path):
    fake, api, team = server
    dest = tmp_path / "backup"
    pb.pull_backup(None, dest, api=api)
    good = (dest / "runs" / RUN / "metrics.jsonl").read_bytes()
    # Server file changes (new manifest) but the transfer is corrupted.
    (team / "runs" / RUN / "metrics.jsonl").write_bytes(b"z" * 5000)
    make_backup_manifest.make_manifests(team)
    fake.corrupt.add(f"runs/{RUN}/metrics.jsonl")
    report = pb.pull_backup(None, dest, api=api)
    row = next(r for r in report.rows if r.artifact_path == "metrics.jsonl" and r.run_id == RUN)
    assert row.verification_status == "failed" and "mismatch" in row.error_message
    assert (dest / "runs" / RUN / "metrics.jsonl").read_bytes() == good
    assert not report.ok
    assert not list((dest / "runs" / RUN).glob("*.part"))


def test_missing_remote_hash_is_unverified(server, tmp_path):
    _, api, team = server
    (team / "backups" / "manifests" / f"{RUN2}.json").unlink()
    report = pb.pull_backup(None, tmp_path / "backup", api=api)
    st = statuses(report)
    assert st[f"{RUN2}/metrics.jsonl"] == "unverified"
    assert st[f"{RUN}/metrics.jsonl"] == "verified"


def test_interrupted_download_resumes_with_range(server, tmp_path):
    fake, api, team = server
    fake.interrupt_once.add(f"runs/{RUN}/metrics.jsonl")
    dest = tmp_path / "backup"
    report = pb.pull_backup(None, dest, api=api)
    assert statuses(report)[f"{RUN}/metrics.jsonl"] == "verified"
    assert f"runs/{RUN}/metrics.jsonl" in fake.range_requests
    assert (dest / "runs" / RUN / "metrics.jsonl").read_bytes() == (team / "runs" / RUN / "metrics.jsonl").read_bytes()


def test_server_timeout_retries_then_succeeds(server, tmp_path):
    fake, api, _ = server
    fake.fail_listing = 2  # two timeouts, third attempt succeeds
    assert pb.pull_backup(None, tmp_path / "backup", api=api).ok


def test_server_timeout_exhausted_raises_without_token(server, tmp_path):
    fake, api, _ = server
    fake.fail_listing = 99
    with pytest.raises(pb.BackupError) as info:
        pb.pull_backup(None, tmp_path / "backup", api=api)
    assert TOKEN not in str(info.value)


def test_unsafe_remote_names_are_rejected(server, tmp_path):
    fake, api, _ = server
    fake.extra_entries = [
        {"name": "..", "type": "directory"},  # hidden/dot names are ignored outright
        {"name": "x/../../etc", "type": "directory"},
        {"name": "run id; rm -rf", "type": "directory"},
    ]
    dest = tmp_path / "backup"
    report = pb.pull_backup(None, dest, api=api)
    failed = [r for r in report.rows if r.verification_status == "failed"]
    assert len(failed) == 2 and all("Unsafe" in r.error_message for r in failed)
    assert not (tmp_path / "etc").exists()


def test_local_target_blocks_traversal(tmp_path):
    from backend.app.exceptions import UnsafePathError

    for bad in ("../x", "/abs", "a\\b", "%2e%2e/x"):
        with pytest.raises(UnsafePathError):
            pb.local_target(tmp_path, RUN, bad)


def test_wrong_token_fails_cleanly(server, tmp_path):
    fake, _, _ = server
    api = pb.JupyterContents("http://jupyter.test", "wrong-token-abcdefghijkl", transport=httpx.MockTransport(fake.handler), sleep=lambda s: None)
    with pytest.raises(pb.BackupError, match="rejected the token"):
        pb.pull_backup(None, tmp_path / "backup", api=api)


def test_dry_run_writes_nothing(server, tmp_path):
    _, api, _ = server
    dest = tmp_path / "backup"
    report = pb.pull_backup(None, dest, api=api, dry_run=True)
    assert set(statuses(report).values()) == {"dry_run"}
    assert not dest.exists()


def test_token_in_url_is_refused(monkeypatch, tmp_path):
    monkeypatch.setenv("COMPACTAI_JUPYTER_URL", "http://x/team17/?token=abc")
    with pytest.raises(pb.BackupError, match="COMPACTAI_JUPYTER_TOKEN"):
        pb.pull_backup(None, tmp_path)


def test_verify_backup_detects_mismatch_and_missing(server, tmp_path):
    _, api, _ = server
    dest = tmp_path / "backup"
    pb.pull_backup(None, dest, api=api)
    assert all(c.status == "match" for c in vb.verify_backup(dest))
    (dest / "runs" / RUN / "metrics.jsonl").write_bytes(b"tampered")
    (dest / "runs" / RUN2 / "meta.json").unlink()
    result = {f"{c.run_id}/{c.path}": c.status for c in vb.verify_backup(dest)}
    assert result[f"{RUN}/metrics.jsonl"] == "mismatch"
    assert result[f"{RUN2}/meta.json"] == "missing"


def test_verify_backup_random_three_against_server_manifest(server, tmp_path):
    _, api, _ = server
    dest = tmp_path / "backup"
    pb.pull_backup(None, dest, api=api)
    checks = vb.verify_backup(dest, sample=3, api=api, seed=1)
    assert len(checks) == 3 and all(c.status == "match" and c.reference == "server manifest" for c in checks)


def test_manifest_generator_is_incremental_and_skips_last_pt(server):
    _, _, team = server
    assert make_backup_manifest.make_manifests(team) == []  # unchanged → nothing rewritten
    import json

    manifest = json.loads((team / "backups" / "manifests" / f"{RUN}.json").read_text(encoding="utf-8"))
    assert "checkpoints/best.pt" in manifest["files"] and "checkpoints/last.pt" not in manifest["files"]


def test_cli_exit_codes(server, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("COMPACTAI_JUPYTER_URL", raising=False)
    assert pb.main(["--dest", str(tmp_path / "b")]) == 2
    assert "COMPACTAI_JUPYTER_URL" in capsys.readouterr().out
    assert vb.main(["--dest", str(tmp_path / "empty")]) == 1  # nothing to verify is not success
