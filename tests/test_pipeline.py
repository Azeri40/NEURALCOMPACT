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


def test_finfet_run_reports_held_out_test_curves():
    rec = run_experiment("finfet", train_overrides={"epochs": 5})
    assert rec["status"] == "completed", rec.get("error")
    assert "fit_test" in rec["metrics"]
    split = rec["data"]["split"]
    assert split["method"] == "curve_holdout"
    assert rec["data"]["n_train"] + rec["data"]["n_val"] + rec["data"]["n_test"] \
        == rec["data"]["n_points"]
    assert not set(split["test_values"]) & set(split["val_values"])


def test_input_scaler_is_fitted_on_training_rows_only():
    """Leakage check (textbook 7.8): normalisation statistics must ignore val/test rows."""
    from neuralcompact.templates import get_template
    from neuralcompact.training.trainer import train

    tpl = get_template("finfet")
    data = tpl.load_data("synthetic")
    low = data.col("vgs") < 0.4          # deliberately lopsided split, so the means differ
    tr = type(data)(data.X[low], data.Y[low], data.input_names, data.output_names, "t")
    va = type(data)(data.X[~low], data.Y[~low], data.input_names, data.output_names, "v")
    model, _ = train(tpl, tr, va, tpl.config("model"), {"epochs": 1, "seed": 0})

    x_mean = model.x_mean.numpy()
    np.testing.assert_allclose(x_mean, tr.X.mean(0), rtol=1e-12)
    assert not np.allclose(x_mean, data.X.mean(0))


def test_unknown_template_raises():
    with pytest.raises(KeyError):
        run_experiment("no_such_device")
