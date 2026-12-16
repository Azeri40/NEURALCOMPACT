"""Training engine: schedule, optimizer, early stopping, checkpoints and exact resume."""

import itertools
import math
import os
import signal

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from neuralcompact import runs
from neuralcompact.pipeline import execute_run, prepare_run
from neuralcompact.templates import get_template
from neuralcompact.training import trainer
from neuralcompact.training.splits import split_for_training
from neuralcompact.training.trainer import build_model, lr_at, make_optimizer, train


@pytest.fixture(scope="module")
def tpl():
    return get_template("finfet")


@pytest.fixture(scope="module")
def splits(tpl):
    tr, va, _, _ = split_for_training(tpl.load_data("synthetic"), tpl.config("training"))
    return tr, va


SMALL = {"type": "pcnn_hard", "hidden": [8, 8], "activation": "tanh",
         "output_transforms": {"qg": "linear", "qd": "linear", "qs": "linear"}}


def _cfg(**kw):
    base = {"epochs": 40, "lr": 3e-3, "seed": 0, "batch_size": 256, "eval_every": 5}
    return {**base, **kw}


def _same_state(a, b):
    return all(torch.equal(a.state_dict()[k], b.state_dict()[k]) for k in a.state_dict())


# ---- learning-rate schedule and optimizer ----------------------------------------------------
def test_schedule_matches_old_cosine_annealing_without_warmup():
    p = torch.nn.Parameter(torch.zeros(1))
    opt = torch.optim.Adam([p], lr=3e-3)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=50)
    for epoch in range(50):
        assert lr_at(epoch, {"lr": 3e-3, "epochs": 50}) == pytest.approx(
            opt.param_groups[0]["lr"], rel=1e-12, abs=1e-18)
        opt.step()
        sched.step()


def test_warmup_then_cosine_to_lr_min():
    cfg = {"lr": 1e-3, "lr_min": 1e-5, "epochs": 1000, "warmup_epochs": 100}
    assert lr_at(0, cfg) == pytest.approx(1e-5)            # 1/100 of peak
    assert lr_at(99, cfg) == pytest.approx(1e-3)           # peak at the end of warm-up
    assert lr_at(100, cfg) == pytest.approx(1e-3)
    assert lr_at(999, cfg) == pytest.approx(1e-5, rel=1e-3)
    lrs = [lr_at(e, cfg) for e in range(100, 1000)]
    assert all(b <= a for a, b in itertools.pairwise(lrs))  # monotone decay after warm-up


def test_weight_decay_only_on_weight_matrices(tpl):
    model = build_model(tpl, SMALL)
    opt = make_optimizer(model, {"weight_decay": 1e-6})
    decayed, plain = opt.param_groups
    assert decayed["weight_decay"] == 1e-6 and plain["weight_decay"] == 0.0
    assert all(p.ndim == 2 for p in decayed["params"])
    assert all(p.ndim == 1 for p in plain["params"])
    assert isinstance(opt, torch.optim.AdamW)


# ---- best weights and early stopping ---------------------------------------------------------
def test_best_checkpoint_is_restored_and_saved(tpl, splits, tmp_path):
    model, info = train(tpl, *splits, SMALL, _cfg(), checkpoint_dir=tmp_path)
    vals = [h["val_latent_mse"] for h in info["history"]]
    assert info["best_val_latent_mse"] == min(vals)
    assert info["best_epoch"] == info["history"][int(np.argmin(vals))]["epoch"]
    best = torch.load(tmp_path / "best.pt", weights_only=False)
    assert best["epoch"] == info["best_epoch"]
    assert all(torch.equal(best["model"][k], v) for k, v in model.state_dict().items())
    assert best["export_params"]["type"] == "pcnn_hard"
    assert (tmp_path / "last.pt").is_file()


def test_early_stopping_when_validation_stops_improving(tpl, splits):
    # lr = 0: the weights never change, so validation never improves after epoch 0
    _, info = train(tpl, *splits, SMALL, _cfg(lr=0.0, epochs=200, eval_every=1, patience=7))
    assert info["stopped_early"] and info["best_epoch"] == 0
    assert info["epochs_run"] == 8
    assert not info["interrupted"]


def test_full_batch_training_is_deterministic(tpl, splits):
    a, ia = train(tpl, *splits, SMALL, _cfg(batch_size="full", epochs=15))
    b, ib = train(tpl, *splits, SMALL, _cfg(batch_size="full", epochs=15))
    assert _same_state(a, b) and ia["history"] == ib["history"]


# ---- checkpoint / resume ---------------------------------------------------------------------
@pytest.mark.parametrize("batch_size", [64, "full"])
def test_interrupted_then_resumed_equals_uninterrupted(tpl, splits, tmp_path, batch_size):
    """Plan section 8.3: N epochs + interruption + N epochs == 2N epochs without a break."""
    cfg = _cfg(batch_size=batch_size, warmup_epochs=5, weight_decay=1e-6, checkpoint_every=7)
    straight, info_s = train(tpl, *splits, SMALL, cfg, checkpoint_dir=tmp_path / "a")

    _, info_1 = train(tpl, *splits, SMALL, {**cfg, "stop_at_epoch": 20},
                      checkpoint_dir=tmp_path / "b")
    assert info_1["interrupted"] and info_1["epochs_run"] == 20
    resumed, info_2 = train(tpl, *splits, SMALL, cfg, checkpoint_dir=tmp_path / "b",
                            resume=True)
    assert info_2["resumed_from_epoch"] == 20 and not info_2["interrupted"]
    assert info_2["history"] == info_s["history"]
    assert _same_state(straight, resumed)


def test_resume_refuses_a_different_config(tpl, splits, tmp_path):
    train(tpl, *splits, SMALL, _cfg(stop_at_epoch=5), checkpoint_dir=tmp_path)
    with pytest.raises(ValueError, match="config differs"):
        train(tpl, *splits, SMALL, _cfg(lr=1e-2), checkpoint_dir=tmp_path, resume=True)


def test_resume_without_checkpoint_fails_clearly(tpl, splits, tmp_path):
    with pytest.raises(FileNotFoundError, match="last.pt"):
        train(tpl, *splits, SMALL, _cfg(), checkpoint_dir=tmp_path, resume=True)


def test_time_budget_stops_safely(tpl, splits, tmp_path):
    _, info = train(tpl, *splits, SMALL, _cfg(max_minutes=0), checkpoint_dir=tmp_path)
    assert info["interrupted"] and info["epochs_run"] == 1
    assert torch.load(tmp_path / "last.pt", weights_only=False)["epoch"] == 1


@pytest.mark.skipif(not hasattr(signal, "SIGUSR1"), reason="SIGUSR1 does not exist on Windows")
def test_sigusr1_saves_and_stops(tpl, splits, tmp_path, monkeypatch):
    real_lr_at = trainer.lr_at

    def lr_with_signal(epoch, cfg):
        if epoch == 3:
            os.kill(os.getpid(), signal.SIGUSR1)
        return real_lr_at(epoch, cfg)

    monkeypatch.setattr(trainer, "lr_at", lr_with_signal)
    _, info = train(tpl, *splits, SMALL, _cfg(), checkpoint_dir=tmp_path)
    assert info["interrupted"] and info["epochs_run"] == 4
    assert (tmp_path / "last.pt").is_file()


# ---- on-region loss term ----------------------------------------------------------------------
def test_on_region_term_changes_training(tpl, splits):
    a, _ = train(tpl, *splits, SMALL, _cfg(epochs=10))
    b, _ = train(tpl, *splits, SMALL,
                 _cfg(epochs=10, on_region={"weight": 0.1, "output": "ids"}))
    assert not _same_state(a, b)


# ---- pipeline: timeout status and resume -----------------------------------------------------
def test_pipeline_timeout_then_resume(tmp_path, monkeypatch):
    monkeypatch.setenv("NC_RUNS_DIR", str(tmp_path))
    rec = prepare_run("finfet", model_overrides={**SMALL},
                      train_overrides={"epochs": 12, "max_minutes": 0})
    rec = execute_run(rec)
    assert rec["status"] == "timeout" and "resume" in rec["error"]
    assert (tmp_path / rec["id"] / "checkpoints" / "last.pt").is_file()

    rec["config"]["training"]["max_minutes"] = None  # new session, new budget
    rec = execute_run(rec, resume=True)
    assert rec["status"] == "completed", rec.get("error")
    assert "error" not in rec
    assert rec["training"]["resumed_from_epoch"] == 1
    assert (tmp_path / rec["id"] / "checkpoints" / "best.pt").is_file()
    assert math.isfinite(rec["metrics"]["fit_test"]["ids"]["log_rmse_decades"])
    assert runs.get_run(rec["id"])["status"] == "completed"


# ---- physics penalty overrides ------------------------------------------------------------------
def test_physics_weights_override_and_disable(tpl):
    types = {c["type"]: c["weight"] for _, c in trainer.active_penalties(tpl)}
    assert types["smoothness"] == pytest.approx(1e-4)
    over = {c["type"]: c["weight"]
            for _, c in trainer.active_penalties(tpl, {"smoothness": 0, "charge_conservation": 2})}
    assert "smoothness" not in over and over["charge_conservation"] == 2.0
    with pytest.raises(ValueError, match="unknown constraint"):
        trainer.active_penalties(tpl, {"no_such_law": 1.0})


def test_penalty_subset_keeps_resume_exact(tpl, splits, tmp_path):
    cfg = _cfg(epochs=12, penalty_points=64, eval_every=3)
    straight, info_s = train(tpl, *splits, SMALL, cfg, checkpoint_dir=tmp_path / "a")
    train(tpl, *splits, SMALL, {**cfg, "stop_at_epoch": 5}, checkpoint_dir=tmp_path / "b")
    resumed, info_r = train(tpl, *splits, SMALL, cfg, checkpoint_dir=tmp_path / "b", resume=True)
    assert info_r["history"] == info_s["history"] and _same_state(straight, resumed)
