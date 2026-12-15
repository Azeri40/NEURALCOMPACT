"""RunStore edge cases: odd metadata, malformed files, limits, filters."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.app.exceptions import (
    ArtifactNotFoundError,
    ArtifactTooLargeError,
    CorruptArtifactError,
    InvalidInputError,
    RunNotFoundError,
)
from backend.app.storage import RunStore, normalize_status, parse_datetime

RUN = "finfet_n-pcnn_hard-20261210-100000-abcdef1"


def make_run(root: Path, run_id: str = RUN, files: dict[str, str | bytes] | None = None) -> Path:
    run = root / run_id
    run.mkdir(parents=True, exist_ok=True)
    for rel, content in (files or {}).items():
        path = run / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    return run


def store(root: Path, **kw) -> RunStore:
    return RunStore(root, cache_ttl_s=0, **kw)


def test_missing_runs_dir_is_unavailable_and_empty(tmp_path):
    s = store(tmp_path / "absent")
    assert s.is_available() is False
    assert s.run_ids() == [] and s.list_runs() == []


def test_invalid_names_are_not_listed(tmp_path):
    make_run(tmp_path)
    (tmp_path / "..hidden").mkdir()
    (tmp_path / ".git").mkdir()
    (tmp_path / "not a run").mkdir()
    (tmp_path / "file.txt").write_text("x")
    assert store(tmp_path).run_ids() == [RUN]


def test_run_lookup_errors(tmp_path):
    s = store(tmp_path)
    assert s.exists("nope-123") is False
    with pytest.raises((RunNotFoundError, InvalidInputError)):
        s.run_dir("../etc")
    (tmp_path / "plainfile-1").write_text("x")
    with pytest.raises(RunNotFoundError):
        s.run_dir("plainfile-1")


def test_status_inferred_and_dates_from_run_id(tmp_path):
    make_run(tmp_path, files={"benchmark.json": "{}"})
    summary = store(tmp_path).get_run(RUN)
    assert summary.status == "completed" and summary.status_source == "inferred"
    assert summary.created_at == datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    assert summary.template == "finfet_n" and summary.model == "pcnn_hard"


def test_unknown_status_without_benchmark_and_duration_from_times(tmp_path):
    make_run(tmp_path, files={"meta.json": json.dumps({"start": "2026-12-10T10:00:00Z", "end": 1765364400})})
    summary = store(tmp_path).get_run(RUN)
    assert summary.status == "unknown"
    assert summary.duration_s is not None


def test_meta_and_config_not_objects(tmp_path):
    make_run(tmp_path, files={"meta.json": "[1]", "config.yaml": "- a\n- b\n"})
    s = store(tmp_path)
    assert s.read_meta(RUN, errors_ok=True) == (None, "meta.json is not a JSON object.")
    with pytest.raises(CorruptArtifactError):
        s.read_meta(RUN)
    assert s.read_config(RUN, errors_ok=True) == (None, "config.yaml is not a mapping.")
    with pytest.raises(CorruptArtifactError):
        s.read_config(RUN)
    summary = s.get_run(RUN)
    assert summary.status == "unknown"


def test_optional_reads_when_missing(tmp_path):
    make_run(tmp_path)
    s = store(tmp_path)
    assert s.read_meta(RUN, missing_ok=True) == (None, None)
    assert s.read_config(RUN, missing_ok=True) == (None, None)
    with pytest.raises(ArtifactNotFoundError):
        s.read_config(RUN)


def test_unsafe_yaml_is_rejected(tmp_path):
    make_run(tmp_path, files={"config.yaml": "!!python/object/apply:os.system ['echo pwned']\n"})
    with pytest.raises(CorruptArtifactError):
        store(tmp_path).read_config(RUN)


def test_wrong_extension_for_parser(tmp_path):
    make_run(tmp_path, files={"a.txt": "x"})
    s = store(tmp_path)
    for reader in (s.read_json, s.read_yaml, s.read_csv):
        with pytest.raises(InvalidInputError):
            reader(RUN, "a.txt")
    with pytest.raises(InvalidInputError):
        s.read_jsonl(RUN, "a.txt")


def test_json_size_limit(tmp_path):
    make_run(tmp_path, files={"big.json": json.dumps({"x": "y" * 5000})})
    with pytest.raises(ArtifactTooLargeError):
        store(tmp_path, max_json_bytes=1000).read_json(RUN, "big.json")


def test_jsonl_skips_non_objects_and_tail_reads(tmp_path):
    lines = [json.dumps({"epoch": i, "train_loss": 1 / (i + 1)}) for i in range(1, 200)]
    make_run(tmp_path, files={"metrics.jsonl": "\n".join(["[1,2]", "\xff"] + lines) + "\n{\"epoch\": 2"})
    records, _, truncated, skipped = store(tmp_path).read_jsonl(RUN, "metrics.jsonl")
    assert records[-1]["epoch"] == 199 and skipped >= 2 and truncated is False
    records, _, truncated, _ = store(tmp_path, max_jsonl_bytes=600).read_jsonl(RUN, "metrics.jsonl")
    assert truncated is True and records and records[-1]["epoch"] == 199


def test_csv_edge_cases(tmp_path):
    make_run(tmp_path, files={"empty.csv": "", "bin.csv": b"\xff\xfe\x00bad", "ok.csv": "﻿a,b\n1,nan\n\n2,\n3,x\n"})
    s = store(tmp_path)
    with pytest.raises(CorruptArtifactError):
        s.read_csv(RUN, "empty.csv")
    with pytest.raises(CorruptArtifactError):
        s.read_csv(RUN, "bin.csv")
    columns, rows, _, truncated = s.read_csv(RUN, "ok.csv", max_rows=2)
    assert columns == ["a", "b"] and truncated is True
    assert rows[0][0] == 1.0 and rows[1] == [2.0, None]


def test_filters(tmp_path):
    make_run(tmp_path, files={"meta.json": json.dumps({"status": "failed"})})
    s = store(tmp_path)
    summary = s.get_run(RUN)
    assert s.matches(summary, {"status": "failed", "template": "finfet_n", "model": "pcnn_hard", "q": "abcdef1"})
    assert not s.matches(summary, {"q": "zzz"})
    assert not s.matches(summary, {"since": datetime(2027, 1, 1, tzinfo=UTC)})
    assert not s.matches(summary, {"until": datetime(2026, 1, 1, tzinfo=UTC)})


@pytest.mark.parametrize(("raw", "expected"), [("COMPLETED", "completed"), ("OUT_OF_MEMORY", "out_of_memory"), (None, None), ("???", None)])
def test_normalize_status(raw, expected):
    got = normalize_status(raw)
    assert (got.value if got else None) == expected


@pytest.mark.parametrize("raw", [None, True, "", "not a date", 1e30])
def test_parse_datetime_invalid(raw):
    assert parse_datetime(raw) is None
