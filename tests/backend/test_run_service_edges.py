"""RunService: config errors, loss downsampling/progress, sorting by missing fields."""

from __future__ import annotations

import json
from pathlib import Path

from backend.app.services.run_service import RunService
from backend.app.storage import RunStore

RUN = "finfet_n-pcnn_hard-20261210-100000-abcdef1"
RUN2 = "finfet_n-mlp-20261211-100000-abcdef2"


def make(root: Path, run_id: str, files: dict[str, str]) -> None:
    run = root / run_id
    run.mkdir(parents=True)
    for rel, text in files.items():
        (run / rel).write_text(text, encoding="utf-8")


def svc(root: Path) -> RunService:
    return RunService(RunStore(root, cache_ttl_s=0))


def test_config_states(tmp_path):
    make(tmp_path, RUN, {"config.yaml": "- not\n- mapping\n"})
    make(tmp_path, RUN2, {"config.yaml": "a: [unclosed\n"})
    assert svc(tmp_path).config(RUN).error == "config.yaml is not a mapping."
    bad = svc(tmp_path).config(RUN2)
    assert bad.available is False and bad.error


def test_config_secrets_are_redacted(tmp_path):
    make(tmp_path, RUN, {"config.yaml": "epochs: 10\napi_key: sk-abcdefabcdefabcdefabcdef\n"})
    cfg = svc(tmp_path).config(RUN).config
    assert cfg["epochs"] == 10 and "sk-abc" not in json.dumps(cfg)


def test_loss_downsampling_keeps_last_point_and_progress(tmp_path):
    lines = "\n".join(json.dumps({"epoch": i, "loss": 1.0 / i}) for i in range(1, 12001))
    make(tmp_path, RUN, {"metrics.jsonl": lines + "\n" + json.dumps({"epoch": "bad"}), "config.yaml": "epochs: 20000\n"})
    loss = svc(tmp_path).loss(RUN, max_points=1000)
    assert len(loss.points) <= 1001 and loss.points[-1].epoch == 12000 and loss.truncated
    assert loss.progress == 12000 / 20000 and loss.skipped_lines == 1
    assert loss.points[0].train_loss == 1.0  # "loss" accepted as train loss


def test_loss_without_total_epochs_has_no_progress(tmp_path):
    make(tmp_path, RUN, {"metrics.jsonl": json.dumps({"epoch": 3, "val_loss": 0.2}), "config.yaml": "epochs: true\n"})
    loss = svc(tmp_path).loss(RUN)
    assert loss.total_epochs is None and loss.progress is None and loss.current_epoch == 3


def test_loss_missing_metrics(tmp_path):
    make(tmp_path, RUN, {"config.yaml": "epochs: 5\n"})
    loss = svc(tmp_path).loss(RUN)
    assert loss.available is False and loss.total_epochs == 5


def test_sort_by_fields_with_missing_values(tmp_path):
    make(tmp_path, RUN, {"meta.json": json.dumps({"status": "completed", "duration_s": 5})})
    make(tmp_path, RUN2, {"meta.json": json.dumps({"status": "failed"})})
    service = svc(tmp_path)
    by_duration = service.list_runs(sort="duration_s", descending=True, filters={}, limit=10, offset=0)
    assert [r.run_id for r in by_duration.items] == [RUN, RUN2]
    by_status = service.list_runs(sort="status", descending=False, filters={}, limit=10, offset=0)
    assert [r.status for r in by_status.items] == ["completed", "failed"]
    assert service.list_runs(sort="model", descending=False, filters={}, limit=1, offset=1).total == 2
