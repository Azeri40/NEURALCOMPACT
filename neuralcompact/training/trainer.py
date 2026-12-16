"""Training engine: data loss in latent space + weighted physics penalties.

Recipe (team plan section 13.2; every item is a ``training`` config key, see ``train``):

* Optimizer AdamW; weight decay only on weight matrices (not on biases).
* Learning rate: linear warm-up, then cosine decay from ``lr`` to ``lr_min``.
* Full-batch (``batch_size: full``) or mini-batch updates.
* Validation every ``eval_every`` epochs; the best weights (lowest validation loss) are kept
  and restored at the end; optional early stopping after ``patience`` epochs without
  improvement.
* Checkpoints in ``checkpoint_dir``: ``last.pt`` (full training state, for resuming) every
  ``checkpoint_every`` epochs and when interrupted, ``best.pt`` (best weights + export params).
* Safe interruption: a time budget (``max_minutes``), a fixed stop epoch (``stop_at_epoch``),
  or SIGUSR1 from Slurm (``sbatch --signal=USR1@120``) saves ``last.pt`` and returns with
  ``info["interrupted"] = True``. Calling ``train(..., resume=True)`` with the same config and
  the same ``checkpoint_dir`` continues exactly where it stopped (same result as one
  uninterrupted run).
* Optional on-region term (plan: alpha * L_lin) so the log-domain loss does not neglect the
  absolute error of large currents.
* Model types (plan 13.2): ``mlp`` (M2), ``pinn_soft`` (M3 = MLP + soft physics penalties on
  collocation points), ``pcnn_hard`` (M4), ``pcnn_sobolev`` (M5 = M4 + gm/gds loss). The
  M3/M5 losses live in ``physics_losses.py``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import signal
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import torch

from neuralcompact.physics.constraints import PENALTIES
from neuralcompact.templates.base import DeviceData, DeviceTemplate

from .models import CompactMLP
from .pcnn import PCNNHard
from .physics_losses import DEFAULT_SOBOLEV, DEFAULT_SOFT, Sobolev, SoftPhysics

MODEL_TYPES = ("mlp", "pinn_soft", "pcnn_hard", "pcnn_sobolev")
MLP_TYPES = ("mlp", "pinn_soft")          # same network; pinn_soft adds the soft penalties
PCNN_TYPES = ("pcnn_hard", "pcnn_sobolev")  # same network; pcnn_sobolev adds L_sob

# Config keys that control *this* session only; changing them does not block a resume.
SESSION_KEYS = ("stop_at_epoch", "max_minutes")


def build_model(template: DeviceTemplate, model_cfg: dict[str, Any]) -> CompactMLP | PCNNHard:
    """``model_cfg["type"]`` picks the architecture: an MLP or the Hard-PCNN (see MODEL_TYPES)."""
    kind = model_cfg.get("type", "mlp")
    outputs = template.outputs
    if kind in PCNN_TYPES:
        pc = model_cfg.get("pcnn", {})
        return PCNNHard(
            template.inputs, outputs, hidden=list(model_cfg.get("hidden", [64, 64])),
            activation=model_cfg.get("activation", "tanh"),
            current_output=pc.get("current_output", "ids"), vgs=pc.get("vgs", "vgs"),
            vds=pc.get("vds", "vds"), symmetric=bool(pc.get("symmetric", True)),
            aux_transforms=model_cfg.get("output_transforms", {}),
            asinh_floor_rel=float(model_cfg.get("asinh_floor_rel", 1e-9)),
        ).double()
    if kind not in MLP_TYPES:
        raise ValueError(f"unknown model type '{kind}' (choose from {MODEL_TYPES})")
    transforms = [model_cfg.get("output_transforms", {}).get(o, "linear") for o in outputs]
    hard_zero = [outputs.index(o) for o in model_cfg.get("hard_zero_outputs", [])]
    return CompactMLP(
        n_in=len(template.inputs), n_out=len(outputs),
        hidden=list(model_cfg.get("hidden", [64, 64])),
        activation=model_cfg.get("activation", "tanh"),
        output_transforms=transforms, hard_zero_outputs=hard_zero,
        asinh_floor_rel=float(model_cfg.get("asinh_floor_rel", 1e-9)),
    ).double()


def masked_mse(pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    """Mean over outputs of each output's mean squared error over its unmasked rows.

    With an all-ones mask this equals the plain ``mean((pred - target) ** 2)``. A PCNN masks
    Vds = 0 rows of the current, where ln(Ids / Vds) is undefined (Ids = 0 holds there anyway).
    """
    per_output = ((pred - target) ** 2 * mask).sum(0) / mask.sum(0).clamp_min(1.0)
    return per_output.mean()


def active_penalties(template: DeviceTemplate, overrides: dict[str, float] | None = None
                     ) -> list[tuple[Any, dict[str, Any]]]:
    """Physics penalties from ``template.yaml`` with per-run weight overrides.

    ``overrides`` (training key ``physics_weights``) maps a constraint type to a new weight;
    0 switches that penalty off for this run, e.g. ``{"smoothness": 0}``.
    """
    overrides = dict(overrides or {})
    known = {c["type"] for c in template.constraints}
    unknown = set(overrides) - known
    if unknown:
        raise ValueError(f"physics_weights: unknown constraint(s) {sorted(unknown)}; "
                         f"this template has {sorted(known)}")
    out = []
    for c in template.constraints:
        weight = float(overrides.get(c["type"], c.get("weight", 0)))
        if weight > 0:
            out.append((PENALTIES[c["type"]], {**c, "weight": weight}))
    return out


def lr_at(epoch: int, train_cfg: dict[str, Any]) -> float:
    """Learning rate for a (0-based) epoch: linear warm-up, then cosine to ``lr_min``.

    With ``warmup_epochs: 0`` and ``lr_min: 0`` this is exactly the old
    ``CosineAnnealingLR(T_max=epochs)`` schedule.
    """
    lr = float(train_cfg.get("lr", 1e-3))
    lr_min = float(train_cfg.get("lr_min", 0.0))
    epochs = int(train_cfg.get("epochs", 500))
    warm = int(train_cfg.get("warmup_epochs", 0))
    if epoch < warm:
        return lr * (epoch + 1) / warm
    progress = (epoch - warm) / max(1, epochs - warm)
    return lr_min + 0.5 * (lr - lr_min) * (1.0 + math.cos(math.pi * progress))


def make_optimizer(model: torch.nn.Module, train_cfg: dict[str, Any]) -> torch.optim.Optimizer:
    """AdamW with weight decay on weight matrices only (biases are not decayed)."""
    decay = [p for p in model.parameters() if p.ndim >= 2]
    no_decay = [p for p in model.parameters() if p.ndim < 2]
    wd = float(train_cfg.get("weight_decay", 0.0))
    betas = tuple(train_cfg.get("betas", (0.9, 0.999)))
    return torch.optim.AdamW([{"params": decay, "weight_decay": wd},
                              {"params": no_decay, "weight_decay": 0.0}],
                             lr=float(train_cfg.get("lr", 1e-3)), betas=betas)


def config_fingerprint(model_cfg: dict[str, Any], train_cfg: dict[str, Any]) -> str:
    cfg = {"model": model_cfg,
           "training": {k: v for k, v in train_cfg.items() if k not in SESSION_KEYS}}
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:16]


@contextlib.contextmanager
def _stop_on_sigusr1(flag: dict[str, bool]) -> Iterator[None]:
    """Set ``flag["stop"]`` on SIGUSR1 (Slurm's pre-timeout warning). No-op on Windows or
    outside the main thread (e.g. inside the API's background tasks)."""
    sig = getattr(signal, "SIGUSR1", None)
    if sig is None or threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = signal.signal(sig, lambda *_: flag.__setitem__("stop", True))
    try:
        yield
    finally:
        signal.signal(sig, previous)


def _rng_state() -> dict[str, Any]:
    return {"torch": torch.get_rng_state(), "numpy": np.random.get_state()}


def _set_rng_state(state: dict[str, Any]) -> None:
    torch.set_rng_state(state["torch"])
    np.random.set_state(state["numpy"])


def train(template: DeviceTemplate, train_data: DeviceData, val_data: DeviceData,
          model_cfg: dict[str, Any], train_cfg: dict[str, Any],
          checkpoint_dir: str | Path | None = None, resume: bool = False
          ) -> tuple[CompactMLP | PCNNHard, dict[str, Any]]:
    """Train a model; returns ``(model, info)``.

    ``train_cfg`` keys (defaults reproduce the original simple loop):

    ============================  =========  ==============================================
    key                           default    meaning
    ============================  =========  ==============================================
    epochs                        500        maximum number of epochs
    lr / lr_min                   1e-3 / 0   peak learning rate / end of cosine decay
    warmup_epochs                 0          linear warm-up length
    weight_decay                  0          AdamW decay on weight matrices
    batch_size                    256        int, or ``full`` for full-batch updates
    eval_every                    log_every  validation interval (epochs); log_every = 50
    patience                      none       early stop after this many epochs w/o gain
    restore_best                  true       return the best-validation weights
    checkpoint_every              200        epochs between ``last.pt`` saves
    on_region                     none       {weight, output, threshold_rel}: alpha*L_lin
    physics_weights               {}         override template penalty weights (0 = off)
    penalty_points                none       penalties on a random subset of this size
    soft_physics                  M3 only    {zero_vds, symmetry, monotonic, points, start,
                                             ramp}: M3 lambdas (0 = off), collocation
                                             points/step, warm start like sobolev
    sobolev                       M5 only    {weight, eps_rel, start, ramp}: beta * L_sob
                                             (gm/gds loss), on after start*epochs
    max_minutes / stop_at_epoch   none       stop safely (saves ``last.pt``) and return
    seed                          0
    ============================  =========  ==============================================

    Note: early stopping with a long cosine schedule can stop while the learning rate is
    still high, before the low-rate phase where most fine fitting happens. Prefer a cosine
    length that matches the budget, and use ``patience`` mainly as a safety stop.
    """
    seed = int(train_cfg.get("seed", 0))
    torch.manual_seed(seed)
    np.random.seed(seed)

    epochs = int(train_cfg.get("epochs", 500))
    eval_every = max(1, int(train_cfg.get("eval_every", train_cfg.get("log_every", 50))))
    patience = train_cfg.get("patience")
    patience = int(patience) if patience is not None else None
    restore_best = bool(train_cfg.get("restore_best", True))
    checkpoint_every = max(1, int(train_cfg.get("checkpoint_every", 200)))
    stop_at = train_cfg.get("stop_at_epoch")
    max_seconds = (float(train_cfg["max_minutes"]) * 60.0
                   if train_cfg.get("max_minutes") is not None else None)
    batch_cfg = train_cfg.get("batch_size", 256)
    full_batch = batch_cfg in (None, "full", 0)
    fingerprint = config_fingerprint(model_cfg, train_cfg)
    ckpt_dir = Path(checkpoint_dir) if checkpoint_dir is not None else None

    model = build_model(template, model_cfg)
    model.fit_normalisation(train_data.X, train_data.Y)

    X = torch.as_tensor(train_data.X, dtype=torch.float64)
    Y = torch.as_tensor(train_data.Y, dtype=torch.float64)
    Z, M = (t.detach() for t in model.latent_targets(X, Y))
    Xv = torch.as_tensor(val_data.X, dtype=torch.float64)
    Zv, Mv = (t.detach() for t in model.latent_targets(
        Xv, torch.as_tensor(val_data.Y, dtype=torch.float64)))
    batch = len(X) if full_batch else int(batch_cfg)

    ctx = {
        "input_index": lambda names: [template.inputs.index(n) for n in (names or template.inputs)],
        "output_index": lambda names: [template.outputs.index(n) for n in (names or template.outputs)],
    }
    penalties = active_penalties(template, train_cfg.get("physics_weights"))
    penalty_points = train_cfg.get("penalty_points")
    penalty_points = int(penalty_points) if penalty_points else None

    # M3 soft-PINN penalties and M5 Sobolev loss (defaults switch on with the model type)
    kind = model_cfg.get("type", "mlp")
    pc = model_cfg.get("pcnn", {})
    current, vgs, vds = (pc.get("current_output", "ids"), pc.get("vgs", "vgs"),
                         pc.get("vds", "vds"))
    soft_cfg = train_cfg.get("soft_physics", DEFAULT_SOFT if kind == "pinn_soft" else None)
    sob_cfg = train_cfg.get("sobolev", DEFAULT_SOBOLEV if kind == "pcnn_sobolev" else None)
    for what, cfg_ in (("soft_physics", soft_cfg), ("sobolev", sob_cfg)):
        if cfg_ is not None and not {current, vgs, vds} <= set(template.inputs + template.outputs):
            raise ValueError(f"{what} needs a transistor template with {vgs}, {vds} -> {current}")
    soft = None
    if soft_cfg is not None:
        if kind not in MLP_TYPES:
            raise ValueError("soft_physics is for the MLP (pinn_soft); the PCNN has it built in")
        soft = SoftPhysics(soft_cfg, train_data.X, template.outputs.index(current),
                           template.inputs.index(vgs), template.inputs.index(vds))
        soft = soft if soft.active else None
    sob = Sobolev(sob_cfg, train_data, current, vgs, vds) if sob_cfg is not None else None
    sob = sob if sob is not None and sob.weight > 0 else None
    # With Sobolev / soft physics on, only epochs where they are active may become "best";
    # otherwise the restored weights could come from the data-only warm-up (M5 would silently
    # be M4, M3 would be M2).
    schedules = ([lambda e: sob.weight_at(e, epochs)] if sob is not None else []) + \
        ([lambda e: soft.factor_at(e, epochs)] if soft is not None else [])
    best_from = max((next((e for e in range(epochs) if f(e) > 0), epochs) for f in schedules),
                    default=0)

    # On-region term: L_lin = mean over {|I| > thr * I_max} of ((I_pred - I) / I_max)^2
    on_cfg = train_cfg.get("on_region") or {}
    on_weight = float(on_cfg.get("weight", 0.0))
    if on_weight > 0:
        j_on = template.outputs.index(on_cfg.get("output", template.outputs[0]))
        i_max = float(Y[:, j_on].abs().max())
        on_mask = Y[:, j_on].abs() > float(on_cfg.get("threshold_rel", 1e-2)) * i_max

    opt = make_optimizer(model, train_cfg)
    history: list[dict[str, float]] = []
    best = {"val": math.inf, "epoch": -1, "state": None}
    start_epoch = 0
    elapsed_before = 0.0

    if resume:
        if ckpt_dir is None or not (ckpt_dir / "last.pt").is_file():
            raise FileNotFoundError(f"resume=True but no last.pt in {ckpt_dir}")
        # Our own file, written below; it holds optimizer/RNG state, so it is not weights-only.
        state = torch.load(ckpt_dir / "last.pt", weights_only=False)
        if state["fingerprint"] != fingerprint:
            raise ValueError("cannot resume: model/training config differs from the checkpoint")
        model.load_state_dict(state["model"])
        opt.load_state_dict(state["optimizer"])
        _set_rng_state(state["rng"])
        history, best = state["history"], state["best"]
        start_epoch, elapsed_before = state["epoch"], state["elapsed_seconds"]

    def save_last(next_epoch: int, elapsed: float) -> None:
        if ckpt_dir is None:
            return
        ckpt_dir.mkdir(parents=True, exist_ok=True)
        torch.save({"fingerprint": fingerprint, "epoch": next_epoch,
                    "model": model.state_dict(), "optimizer": opt.state_dict(),
                    "rng": _rng_state(), "history": history, "best": best,
                    "elapsed_seconds": elapsed}, ckpt_dir / "last.pt")

    def save_best() -> None:
        if ckpt_dir is None:
            return
        ckpt_dir.mkdir(parents=True, exist_ok=True)
        torch.save({"fingerprint": fingerprint, "epoch": best["epoch"], "val": best["val"],
                    "model": best["state"], "model_type": model_cfg.get("type", "mlp"),
                    "export_params": model.export_params()}, ckpt_dir / "best.pt")

    stop = {"stop": False}
    interrupted = stopped_early = False
    epoch = start_epoch - 1
    t0 = time.perf_counter()
    loss = torch.zeros((), dtype=torch.float64)
    with _stop_on_sigusr1(stop):
        for epoch in range(start_epoch, epochs):
            for group in opt.param_groups:
                group["lr"] = lr_at(epoch, train_cfg)
            model.train()
            order = torch.arange(len(X)) if full_batch else torch.randperm(len(X))
            for k in range(0, len(X), batch):
                idx = order[k:k + batch]
                xb = X[idx]
                loss = masked_mse(model.latent(xb), Z[idx], M[idx])
                if on_weight > 0 and bool(on_mask[idx].any()):
                    sel = idx[on_mask[idx]]
                    err = (model(X[sel])[:, j_on] - Y[sel, j_on]) / i_max
                    loss = loss + on_weight * torch.mean(err ** 2)
                if penalties:
                    xp = xb
                    if penalty_points is not None and len(xb) > penalty_points:
                        xp = xb[torch.randperm(len(xb))[:penalty_points]]  # collocation subset
                    for fn, cfg in penalties:
                        loss = loss + float(cfg["weight"]) * fn(model.scaled, xp, cfg, ctx)
                soft_f = soft.factor_at(epoch, epochs) if soft is not None else 0.0
                if soft_f > 0:
                    loss = loss + soft_f * soft(model)
                beta = sob.weight_at(epoch, epochs) if sob is not None else 0.0
                if beta > 0:
                    loss = loss + beta * sob.loss(model, xb, idx)
                opt.zero_grad()
                loss.backward()
                opt.step()

            if epoch % eval_every == 0 or epoch == epochs - 1:
                model.eval()
                with torch.no_grad():
                    val = float(masked_mse(model.latent(Xv), Zv, Mv))
                history.append({"epoch": epoch, "train_loss": float(loss.detach()),
                                "val_latent_mse": val, "lr": lr_at(epoch, train_cfg)})
                if epoch >= best_from and val < best["val"]:
                    best = {"val": val, "epoch": epoch,
                            "state": {k: v.detach().clone()
                                      for k, v in model.state_dict().items()}}
                    save_best()
                elif (patience is not None and epoch >= best_from
                      and epoch - max(best["epoch"], best_from) >= patience):
                    stopped_early = True

            elapsed = elapsed_before + time.perf_counter() - t0
            if stopped_early:
                break
            if ((stop_at is not None and epoch + 1 >= int(stop_at) and epoch + 1 < epochs)
                    or (max_seconds is not None and elapsed >= max_seconds)
                    or stop["stop"]):
                interrupted = epoch + 1 < epochs
                if interrupted:
                    save_last(epoch + 1, elapsed)
                    break
            if (epoch + 1) % checkpoint_every == 0:
                save_last(epoch + 1, elapsed)

    total = elapsed_before + time.perf_counter() - t0
    if not interrupted:
        save_last(epoch + 1, total)
        if restore_best and best["state"] is not None:
            model.load_state_dict(best["state"])
    info = {"history": history, "train_seconds": total,
            "n_params": sum(p.numel() for p in model.parameters()),
            "epochs_run": epoch + 1, "best_epoch": best["epoch"],
            "best_val_latent_mse": best["val"], "stopped_early": stopped_early,
            "interrupted": interrupted, "resumed_from_epoch": start_epoch if resume else None,
            "restored_best": bool(restore_best and not interrupted and best["state"] is not None),
            "config_fingerprint": fingerprint}
    return model.eval(), info
