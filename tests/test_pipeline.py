"""Short end-to-end training run (skipped when PyTorch is not installed)."""

import json

import numpy as np
import pytest

pytest.importorskip("torch")

from neuralcompact.inference import numpy_predict  # noqa: E402
from neuralcompact.pipeline import run_experiment  # noqa: E402


@pytest.fixture(autouse=True)
def _runs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("NC_RUNS_DIR", str(tmp_path))


def test_finfet_pipeline_logs_a_complete_run(tmp_path):
    rec = run_experiment("finfet", train_overrides={"epochs": 20})
    assert rec["status"] == "completed", rec.get("error")
    assert {"fit", "physics", "figures_of_merit", "fit_validation"} <= set(rec["metrics"])
    run_dir = tmp_path / rec["id"]
    assert (run_dir / "model.va").read_text().startswith("// Generated")
    assert rec["metrics"]["verilog_a_parity"]["passed"], rec["metrics"]["verilog_a_parity"]

    # Exported params reproduce I(0, 0) = 0 exactly (hard constraint)
    params = json.loads((run_dir / "model.json").read_text())
    y0 = numpy_predict(params)(np.zeros((1, 2)))[0, 0]
    assert y0 == 0.0


def test_unknown_template_raises():
    with pytest.raises(KeyError):
        run_experiment("no_such_device")
