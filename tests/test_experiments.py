"""HP random search and ablation runners (neuralcompact.experiments)."""

import json

import pytest

pytest.importorskip("torch")

from neuralcompact import runs
from neuralcompact.experiments.ablation import _merge, config_hash, run_ablation
from neuralcompact.experiments.hp_search import load_space, run_search, sample_trial
from neuralcompact.pipeline import prepare_run

TINY = {"epochs": 2, "physics_weights": {"smoothness": 0}}


@pytest.fixture(autouse=True)
def _runs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("NC_RUNS_DIR", str(tmp_path / "runs"))


def _n_runs():
    return len(list(runs.runs_dir().glob("*/run.json")))


def _tiny_space(**kw):
    return {**load_space(None), "trials": 3, "width": [4, 6], "depth": [1, 2],
            "training": TINY, **kw}


# ----------------------------------------------------------------------------- HP search
def test_trials_are_deterministic_and_inside_the_space():
    space = load_space(None)
    assert sample_trial(space, 7) == sample_trial(space, 7)
    assert sample_trial(space, 7) != sample_trial(space, 8)
    for i in range(30):
        cfg = sample_trial(space, i)
        assert set(cfg["model"]["hidden"]) <= {32, 64, 128}
        assert 2 <= len(cfg["model"]["hidden"]) <= 4
        assert cfg["model"]["activation"] in ("tanh", "silu")
        assert 3e-4 <= cfg["training"]["lr"] <= 3e-3


def test_model_specific_hyper_parameters_are_sampled():
    soft = sample_trial({**load_space(None), "model_type": "pinn_soft"}, 0)["training"]
    lam = soft["soft_physics"]
    assert lam["zero_vds"] == lam["symmetry"] == lam["monotonic"]
    assert 1e-3 <= lam["zero_vds"] <= 1e-1
    sob = sample_trial({**load_space(None), "model_type": "pcnn_sobolev"}, 0)["training"]
    assert 1e-3 <= sob["sobolev"]["weight"] <= 1e-1


def test_search_ranks_on_validation_and_resumes(tmp_path):
    out = tmp_path / "hp"
    summary = run_search("finfet", _tiny_space(), out)
    assert summary["n_completed"] == 3 and _n_runs() == 3
    vals = [e["val_log_rmse"] for e in summary["ranked"]]
    assert vals == sorted(vals)
    assert summary["best"]["val_log_rmse"] == vals[0]
    assert "fit_test" not in (out / "summary.json").read_text()   # test set stays unseen
    assert runs.get_run(summary["best"]["run_id"])["config"]["model"]["label"].startswith("hp-")

    summary = run_search("finfet", _tiny_space(trials=4), out)   # one more trial only
    assert summary["n_completed"] == 4 and _n_runs() == 4


def test_interrupted_trial_is_continued_not_duplicated(tmp_path):
    out = tmp_path / "hp"
    out.mkdir()
    space = _tiny_space(trials=1)
    cfg = sample_trial(space, 0)
    rec = prepare_run("finfet", model_overrides={**cfg["model"], "label": "hp-x-00"},
                      train_overrides=cfg["training"])
    (out / "results.jsonl").write_text(json.dumps(
        {"trial": 0, "status": "started", "run_id": rec["id"], "config": cfg}) + "\n")
    summary = run_search("finfet", space, out)       # killed before last.pt: run it again
    assert summary["best"]["run_id"] == rec["id"] and _n_runs() == 1


# ----------------------------------------------------------------------------- ablation
def test_merge_is_nested():
    assert _merge({"a": {"x": 1, "y": 2}, "b": 1}, {"a": {"y": 3}}) == {"a": {"x": 1, "y": 3},
                                                                        "b": 1}


def _plan(**a4_model):
    return {"template": "finfet", "seeds": [0, 1], "reference": "A0",
            "common": {"model": {"hidden": [6]}, "training": TINY},
            "configs": [{"id": "A0", "question": "ref", "model": {"type": "mlp"}},
                        {"id": "A4", "question": "hard", "model": {"type": "pcnn_hard",
                                                                    **a4_model}}]}


def test_ablation_builds_t5_and_skips_finished_runs(tmp_path):
    out = tmp_path / "abl"
    res = run_ablation(_plan(), out)
    assert res["status"] == "completed" and _n_runs() == 4
    rows = {r["id"]: r for r in res["t5"]["rows"]}
    assert rows["A0"]["n"] == rows["A4"]["n"] == 2
    assert rows["A0"]["vs_reference"] is None
    assert set(rows["A4"]["vs_reference"]) == {"p_value", "cohens_d"}
    assert rows["A4"]["eps_0"]["mean"] == 0.0           # hard I(0) = 0
    md = (out / "ablation.md").read_text(encoding="utf-8")
    assert "# Ablation (T5)" in md and "## T1" in md

    run_ablation(_plan(), out)                          # nothing new to run
    assert _n_runs() == 4
    run_ablation(_plan(activation="silu"), out)         # A4 changed: only A4 re-runs
    assert _n_runs() == 6


def test_config_hash_tracks_every_override():
    assert config_hash({"type": "mlp"}, {"seed": 0}) != config_hash({"type": "mlp"}, {"seed": 1})


def test_relu_negative_control_runs_end_to_end():
    from neuralcompact.pipeline import run_experiment

    rec = run_experiment("finfet", model_overrides={"type": "pcnn_hard", "hidden": [6],
                                                    "activation": "relu"},
                         train_overrides=TINY)
    assert rec["status"] == "completed", rec.get("error")
    va = (runs.runs_dir() / rec["id"] / "model.va").read_text()
    assert "max(" in va
