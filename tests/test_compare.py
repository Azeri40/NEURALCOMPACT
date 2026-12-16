"""Model comparison tables (neuralcompact.benchmark.compare)."""

import json

import pytest

pytest.importorskip("sklearn")

from neuralcompact.benchmark.compare import compare, to_markdown
from neuralcompact.pipeline import run_experiment


@pytest.fixture(autouse=True)
def _runs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("NC_RUNS_DIR", str(tmp_path))


def _poly(**model):
    rec = run_experiment("finfet", model_overrides={"type": "poly_ridge", **model})
    assert rec["status"] == "completed", rec.get("error")
    return rec


def test_tables_are_built_from_completed_runs():
    rec = _poly()
    result = compare("finfet", latency=True)
    assert list(result["groups"]) == ["poly_ridge"]
    g = result["groups"]["poly_ridge"]
    assert g["run_ids"] == [rec["id"]]
    assert {"log_rmse_dec", "nrmse_on_pct", "mae_on_A", "max_rel_on_pct"} <= set(g["T1"])
    assert {"eps_0", "eps_gst", "monotonic_viol_pct", "kink_index"} <= set(g["T2"])
    assert g["latency"]["batch_1_s"]["mean"] > 0
    md = to_markdown(result)
    for title in ("## T1", "## T2", "## T3", "## Cost", "M1a Poly Ridge", rec["id"]):
        assert title in md
    json.dumps(result, default=str)  # report is serialisable


def test_re_evaluation_matches_the_pipeline_metric():
    """Same rows, same definition: compare's log-RMSE equals the run's own fit_test value."""
    rec = _poly()
    t1 = compare("finfet", latency=False)["groups"]["poly_ridge"]["T1"]
    assert t1["log_rmse_dec"]["mean"] == pytest.approx(
        rec["metrics"]["fit_test"]["ids"]["log_rmse_decades"], rel=1e-9)


def test_baseline_physics_violations_are_reported():
    _poly()
    t2 = compare("finfet", latency=False)["groups"]["poly_ridge"]["T2"]
    assert t2["eps_0"]["mean"] > 1e-3            # no I(Vds = 0) = 0 constraint
    assert t2["physics_pass_runs"] == 0
    assert "zero_current_at_zero_vds" in t2["physics_failed"]


def test_runs_are_grouped_by_label():
    a, b = _poly(label="A0"), _poly(label="A1")
    groups = compare("finfet", latency=False)["groups"]
    assert set(groups) == {"A0", "A1"}
    assert groups["A0"]["run_ids"] == [a["id"]] and groups["A1"]["run_ids"] == [b["id"]]


def test_refuses_runs_with_different_test_sets():
    _poly()
    other = run_experiment("finfet", model_overrides={"type": "poly_ridge"}, train_overrides={
        "split": {"method": "curve_holdout", "curve_input": "vgs", "period": 5,
                  "val_slot": 1, "test_slot": 4}})
    assert other["status"] == "completed", other.get("error")
    with pytest.raises(ValueError, match="different rows"):
        compare("finfet", latency=False)


def test_no_runs_is_a_clear_error():
    with pytest.raises(ValueError, match="no completed"):
        compare("finfet")


def test_hard_pcnn_is_exact_in_the_table():
    pytest.importorskip("torch")
    rec = run_experiment("finfet", model_overrides={"type": "pcnn_hard", "hidden": [8]},
                         train_overrides={"epochs": 3})
    assert rec["status"] == "completed", rec.get("error")
    t2 = compare("finfet", latency=False)["groups"]["pcnn_hard"]["T2"]
    assert t2["eps_0"]["mean"] == 0.0
    assert t2["eps_gst"]["mean"] < 1e-12
