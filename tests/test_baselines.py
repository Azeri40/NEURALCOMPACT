"""Classical baselines M1a Polynomial Ridge / M1b LightGBM (no torch needed)."""

import json

import numpy as np
import pytest

pytest.importorskip("sklearn")

from neuralcompact.inference import numpy_predict
from neuralcompact.templates import get_template
from neuralcompact.templates.base import DeviceData
from neuralcompact.training.baselines import (
    _targets,
    fit_baseline,
    fit_poly_ridge,
)
from neuralcompact.training.splits import split_for_training

TPL = get_template("finfet")


@pytest.fixture(scope="module")
def splits():
    data = TPL.load_data("synthetic")
    train, val, test, _ = split_for_training(data, TPL.config("training"))
    return train, val, test


def _cfg(kind, **extra):
    return {**TPL.config("model"), "type": kind, **extra}


def _log_rmse(pred, ref):
    return float(np.sqrt(np.mean((np.log10(pred) - np.log10(ref)) ** 2)))


def test_current_target_is_log10_on_positive_vds_rows_only(splits):
    train = splits[0]
    transform, keep, y = _targets(train, _cfg("poly_ridge"))[0]
    assert transform == "log10"
    assert np.all(train.col("vds")[keep] > 0)
    assert np.sum(~keep) == np.sum(train.col("vds") == 0)  # only the Vds = 0 rows are dropped
    np.testing.assert_allclose(10 ** y, train.col("ids")[keep])


def test_poly_ridge_recovers_an_exact_polynomial():
    """If log10(I) really is a cubic, CV picks a working fit and the error is ~0."""
    vg, vd = np.meshgrid(np.linspace(0, 1, 21), np.linspace(0.05, 1, 12), indexing="ij")
    X = np.stack([vg.ravel(), vd.ravel()], 1)
    log_i = -9 + 4 * X[:, 0] - 1.5 * X[:, 0] ** 2 + 0.3 * X[:, 0] * X[:, 1] + 0.2 * X[:, 1] ** 3
    data = DeviceData(X, (10 ** log_i)[:, None], ["vgs", "vds"], ["ids"], "unit-test", {})
    params, info = fit_poly_ridge(data, {"type": "poly_ridge"}, {})
    pred = numpy_predict(params)(X)[:, 0]
    assert _log_rmse(pred, 10 ** log_i) < 1e-4
    assert info["selection"]["ids"]["cv_rmse"] < 1e-4


def test_poly_ridge_choice_ignores_validation_and_test(splits):
    """Degree/alpha come from grouped CV on train only: other val data, same model."""
    train, val, _ = splits
    shuffled = DeviceData(val.X, val.Y[::-1].copy(), val.input_names, val.output_names,
                          val.source, val.meta)
    a, _ = fit_baseline(train, val, _cfg("poly_ridge"), TPL.config("training"))
    b, _ = fit_baseline(train, shuffled, _cfg("poly_ridge"), TPL.config("training"))
    assert a == b


def test_poly_ridge_export_is_numpy_only_and_round_trips(splits):
    train, val, test = splits
    params, info = fit_baseline(train, val, _cfg("poly_ridge"), TPL.config("training"))
    params2 = json.loads(json.dumps(params))  # what model.json stores
    np.testing.assert_array_equal(numpy_predict(params)(test.X), numpy_predict(params2)(test.X))
    assert all(3 <= o["degree"] <= 7 for o in params["outputs"])
    assert info["n_params"] == sum(len(o["coef"]) + 1 for o in params["outputs"])
    assert "torch" not in json.dumps(params)


def test_unknown_baseline_type_is_rejected(splits):
    with pytest.raises(ValueError, match="unknown baseline"):
        fit_baseline(splits[0], splits[1], {"type": "svm"}, {})


def test_baseline_has_no_zero_current_constraint(splits):
    """M1 has no physics: at Vds = 0 it predicts 10**f > 0 instead of exactly 0."""
    train, val, _ = splits
    params, _ = fit_baseline(train, val, _cfg("poly_ridge"), TPL.config("training"))
    X0 = np.stack([np.linspace(0.3, 0.9, 7), np.zeros(7)], 1)
    assert np.all(numpy_predict(params)(X0)[:, 0] > 0)


# ----------------------------------------------------------------------------- LightGBM
def test_lgbm_is_deterministic_and_piecewise_constant(splits):
    pytest.importorskip("lightgbm")
    train, val, test = splits
    cfg = _cfg("lgbm")
    a, info = fit_baseline(train, val, cfg, TPL.config("training"))
    b, _ = fit_baseline(train, val, cfg, TPL.config("training"))
    assert a == b
    assert info["selection"]["ids"]["n_trees"] >= 1
    predict = numpy_predict(json.loads(json.dumps(a)))
    assert _log_rmse(predict(test.X)[:, 0][test.col("vds") > 0],
                     test.col("ids")[test.col("vds") > 0]) < 0.5
    # trees are step functions: a 1 uV step in Vgs almost never changes the current,
    # so gm from the model is 0 almost everywhere -> unusable in SPICE (plan 13.2)
    X = np.stack([np.linspace(0.0, 0.8, 200), np.full(200, 0.5)], 1)
    dI = predict(X + [1e-6, 0])[:, 0] - predict(X)[:, 0]
    assert np.mean(dI == 0) > 0.9


# ----------------------------------------------------------------------------- pipeline
@pytest.mark.parametrize("kind", ["poly_ridge", "lgbm"])
def test_pipeline_runs_baselines_without_export(kind, tmp_path, monkeypatch):
    if kind == "lgbm":
        pytest.importorskip("lightgbm")
    monkeypatch.setenv("NC_RUNS_DIR", str(tmp_path))
    from neuralcompact.pipeline import run_experiment

    rec = run_experiment("finfet", model_overrides={"type": kind})
    assert rec["status"] == "completed", rec.get("error")
    assert {"fit_validation", "fit_test", "physics", "figures_of_merit"} <= set(rec["metrics"])
    assert "verilog_a" not in rec["artifacts"]
    assert not (tmp_path / rec["id"] / "model.va").exists()
    assert rec["metrics"]["export"]["verilog_a"].startswith("skipped")
    zero_vds = next(c for c in rec["metrics"]["physics"]
                    if c.get("name", c.get("check")) == "zero_current_at_zero_vds")
    assert zero_vds["passed"] is False
