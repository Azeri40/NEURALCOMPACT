"""RunStore unit tests (PDF §8.2 item 14: path traversal rejected; missing run -> 404)."""

from __future__ import annotations

import hashlib
import json
import os

import pytest

from backend.app.exceptions import (
    ArtifactForbiddenError,
    ArtifactNotFoundError,
    ArtifactTooLargeError,
    CorruptArtifactError,
    InvalidInputError,
    RunNotFoundError,
    UnsafePathError,
)
from backend.app.schemas import RunStatus
from backend.app.storage import RunStore, normalize_status, parse_datetime
from tests.conftest import COMPLETED, COMPLETED_MLP, FAILED, RRAM, RUNNING


@pytest.fixture()
def store(team) -> RunStore:
    return RunStore(team["runs_dir"], cache_ttl_s=0)


def test_list_runs_finds_all_fixture_runs(store):
    ids = {r.run_id for r in store.list_runs()}
    assert ids == {COMPLETED, COMPLETED_MLP, RUNNING, RRAM, FAILED}
    assert all(r.is_fixture for r in store.list_runs())


def test_filters(store):
    assert {r.run_id for r in store.list_runs({"model": "mlp"})} == {COMPLETED_MLP, FAILED}
    assert {r.run_id for r in store.list_runs({"status": "failed"})} == {FAILED}
    assert {r.run_id for r in store.list_runs({"q": "ddddddd"})} == {RRAM}


def test_get_run_reads_meta_and_config(store):
    run = store.get_run(COMPLETED)
    assert run.template == "finfet_n"
    assert run.model == "pcnn_hard"
    assert run.status == RunStatus.completed
    assert run.status_source == "meta.json"
    assert run.seed == 0
    assert run.duration_s == pytest.approx(41.5 * 60)
    assert run.availability["benchmark"] and run.availability["verilog_a"]


def test_missing_run_raises_not_found(store):
    with pytest.raises(RunNotFoundError):
        store.get_run("finfet_n-pcnn-20261218-143005-a1b2c3d")


@pytest.mark.parametrize("bad", ["../etc", "..", "a/b", "a\\b", "", "x" * 200, "/abs", "C:"])
def test_invalid_run_ids_rejected(store, bad):
    with pytest.raises((InvalidInputError, RunNotFoundError)):
        store.run_dir(bad)


@pytest.mark.parametrize(
    "path",
    ["../meta.json", "spice/../../x.json", "/etc/passwd", "C:/Windows/win.ini", "spice\\dc.csv",
     "..%2Fmeta.json", ".hidden.json", "spice//dc.csv", "./meta.json", "con.json", "a/b/c/d/e/f/g.json"],
)
def test_traversal_and_unsafe_paths_rejected(store, path):
    with pytest.raises(UnsafePathError):
        store.resolve_artifact(COMPLETED, path)


def test_checkpoints_are_never_served(store):
    with pytest.raises(ArtifactForbiddenError):
        store.read_artifact(COMPLETED, "checkpoints/best.pt")
    listing = {a.path: a for a in store.list_artifacts(COMPLETED)}
    assert listing["checkpoints/best.pt"].downloadable is False


def test_unknown_extension_forbidden(store, team):
    (team["runs_dir"] / COMPLETED / "evil.html").write_text("<script>", encoding="utf-8")
    with pytest.raises(ArtifactForbiddenError):
        store.resolve_artifact(COMPLETED, "evil.html")
    assert "evil.html" not in {a.path for a in store.list_artifacts(COMPLETED)}


def test_missing_artifact(store):
    with pytest.raises(ArtifactNotFoundError):
        store.read_artifact(COMPLETED, "spice/nope.csv")


def test_read_json_provenance_hash_matches_bytes(store, team):
    data, prov = store.read_json(COMPLETED, "benchmark.json")
    raw = (team["runs_dir"] / COMPLETED / "benchmark.json").read_bytes()
    assert prov.sha256 == hashlib.sha256(raw).hexdigest()
    assert prov.run_id == COMPLETED and prov.artifact == "benchmark.json" and prov.fixture
    assert data["eval_protocol"] == "test_B"


def test_corrupt_json_reported_not_repaired(store):
    with pytest.raises(CorruptArtifactError):
        store.read_json(FAILED, "benchmark.json")


def test_jsonl_skips_partial_last_line(store):
    records, _, truncated, skipped = store.read_jsonl(RUNNING, "metrics.jsonl")
    assert len(records) == 120 and skipped == 1 and not truncated


def test_jsonl_tail_read_when_large(team):
    store = RunStore(team["runs_dir"], max_jsonl_bytes=2048, cache_ttl_s=0)
    records, _, truncated, _ = store.read_jsonl(COMPLETED, "metrics.jsonl")
    assert truncated and records and records[-1]["epoch"] == 300


def test_size_limit(team):
    store = RunStore(team["runs_dir"], max_json_bytes=1024, cache_ttl_s=0)
    with pytest.raises(ArtifactTooLargeError):
        store.read_json(COMPLETED, "benchmark.json")


def test_unsafe_yaml_is_not_executed(store, team):
    config = team["runs_dir"] / COMPLETED_MLP / "config.yaml"
    config.write_text("!!python/object/apply:os.system ['echo pwned']\n", encoding="utf-8")
    with pytest.raises(CorruptArtifactError):
        store.read_yaml(COMPLETED_MLP, "config.yaml")
    config_data, error = store.read_config(COMPLETED_MLP, errors_ok=True)
    assert config_data is None and "YAML" in error


def test_csv_reading(store):
    columns, rows, _prov, truncated = store.read_csv(COMPLETED, "curves/iv_transfer.csv")
    assert columns == ["vgs", "vds", "i_ref", "i_pred"]
    assert len(rows) == 162 and not truncated
    assert isinstance(rows[0][0], float)
    _, rows, _, truncated = store.read_csv(COMPLETED, "curves/iv_transfer.csv", max_rows=10)
    assert len(rows) == 10 and truncated


def test_manifest_completeness_and_hashes(store):
    manifest = store.manifest(COMPLETED, with_hashes=True)
    assert manifest.expected_present["benchmark.json"]
    assert "figures/iv_transfer.png" in manifest.missing
    assert not manifest.complete
    hashed = [a for a in manifest.artifacts if a.downloadable]
    assert all(a.sha256 and len(a.sha256) == 64 for a in hashed)
    assert all(a.sha256 is None for a in manifest.artifacts if not a.downloadable)


def test_symlink_escape_rejected(store, team, tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"secret": 1}), encoding="utf-8")
    link = team["runs_dir"] / COMPLETED / "link.json"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted on this system")
    with pytest.raises(UnsafePathError):
        store.read_json(COMPLETED, "link.json")
    assert "link.json" not in {a.path for a in store.list_artifacts(COMPLETED)}


def test_symlinked_run_directory_not_listed(store, team, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    try:
        os.symlink(target, team["runs_dir"] / "linked-run", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted on this system")
    assert "linked-run" not in store.run_ids()
    with pytest.raises(RunNotFoundError):
        store.run_dir("linked-run")


def test_store_never_modifies_runs(store, team):
    def snapshot():
        return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in team["runs_dir"].rglob("*") if p.is_file()}

    before = snapshot()
    for run in store.list_runs():
        store.manifest(run.run_id, with_hashes=True)
        store.read_config(run.run_id, missing_ok=True, errors_ok=True)
    assert snapshot() == before
    assert not any(name.startswith(("write", "delete", "save", "remove")) for name in dir(store))


def test_summary_cache_invalidated_on_change(store, team):
    assert store.get_run(COMPLETED_MLP).status == RunStatus.completed
    meta_path = team["runs_dir"] / COMPLETED_MLP / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["status"] = "failed"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    os.utime(meta_path, ns=(1, 10**18))
    assert store.get_run(COMPLETED_MLP).status == RunStatus.failed


def test_runs_dir_missing(tmp_path):
    store = RunStore(tmp_path / "nope")
    assert not store.is_available()
    assert store.list_runs() == []


@pytest.mark.parametrize(
    "raw,expected",
    [("COMPLETED", RunStatus.completed), ("CANCELLED+", RunStatus.cancelled), ("OUT_OF_MEMORY", RunStatus.out_of_memory),
     ("done", RunStatus.completed), ("weird", None), (None, None), ("cancelled by 123", RunStatus.cancelled)],
)
def test_normalize_status(raw, expected):
    assert normalize_status(raw) == expected


def test_parse_datetime():
    assert parse_datetime("2026-12-01T12:00:00Z").tzinfo is not None
    assert parse_datetime("garbage") is None
    assert parse_datetime(True) is None
    assert parse_datetime(0).year == 1970
