"""Training loop: data loss in latent space + weighted physics penalties."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import torch

from neuralcompact.physics.constraints import PENALTIES
from neuralcompact.templates.base import DeviceData, DeviceTemplate

from .models import CompactMLP
from .pcnn import PCNNHard

MODEL_TYPES = ("mlp", "pcnn_hard")


def build_model(template: DeviceTemplate, model_cfg: dict[str, Any]) -> CompactMLP | PCNNHard:
    """``model_cfg["type"]`` picks the architecture: ``mlp`` (default) or ``pcnn_hard``."""
    kind = model_cfg.get("type", "mlp")
    outputs = template.outputs
    if kind == "pcnn_hard":
        pc = model_cfg.get("pcnn", {})
        return PCNNHard(
            template.inputs, outputs, hidden=list(model_cfg.get("hidden", [64, 64])),
            activation=model_cfg.get("activation", "tanh"),
            current_output=pc.get("current_output", "ids"), vgs=pc.get("vgs", "vgs"),
            vds=pc.get("vds", "vds"), symmetric=bool(pc.get("symmetric", True)),
            aux_transforms=model_cfg.get("output_transforms", {}),
            asinh_floor_rel=float(model_cfg.get("asinh_floor_rel", 1e-9)),
        ).double()
    if kind != "mlp":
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


def train(template: DeviceTemplate, train_data: DeviceData, val_data: DeviceData,
          model_cfg: dict[str, Any], train_cfg: dict[str, Any]
          ) -> tuple[CompactMLP | PCNNHard, dict[str, Any]]:
    seed = int(train_cfg.get("seed", 0))
    torch.manual_seed(seed)
    np.random.seed(seed)

    model = build_model(template, model_cfg)
    model.fit_normalisation(train_data.X, train_data.Y)

    X = torch.as_tensor(train_data.X, dtype=torch.float64)
    Z, M = (t.detach() for t in model.latent_targets(
        X, torch.as_tensor(train_data.Y, dtype=torch.float64)))
    Xv = torch.as_tensor(val_data.X, dtype=torch.float64)
    Zv, Mv = (t.detach() for t in model.latent_targets(
        Xv, torch.as_tensor(val_data.Y, dtype=torch.float64)))

    ctx = {
        "input_index": lambda names: [template.inputs.index(n) for n in (names or template.inputs)],
        "output_index": lambda names: [template.outputs.index(n) for n in (names or template.outputs)],
    }
    penalties = [(PENALTIES[c["type"]], c) for c in template.constraints if c.get("weight", 0) > 0]

    opt = torch.optim.Adam(model.parameters(), lr=float(train_cfg.get("lr", 1e-3)))
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=int(train_cfg.get("epochs", 500)))
    batch = int(train_cfg.get("batch_size", 256))
    history: list[dict[str, float]] = []
    t0 = time.perf_counter()

    for epoch in range(int(train_cfg.get("epochs", 500))):
        model.train()
        perm = torch.randperm(len(X))
        for k in range(0, len(X), batch):
            idx = perm[k:k + batch]
            loss = masked_mse(model.latent(X[idx]), Z[idx], M[idx])
            xb = X[idx]
            for fn, cfg in penalties:
                loss = loss + float(cfg["weight"]) * fn(model.scaled, xb, cfg, ctx)
            opt.zero_grad()
            loss.backward()
            opt.step()
        sched.step()
        if epoch % max(1, int(train_cfg.get("log_every", 50))) == 0 or epoch == int(train_cfg.get("epochs", 500)) - 1:
            model.eval()
            with torch.no_grad():
                val = float(masked_mse(model.latent(Xv), Zv, Mv))
            history.append({"epoch": epoch, "train_loss": float(loss.detach()), "val_latent_mse": val})

    info = {"history": history, "train_seconds": time.perf_counter() - t0,
            "n_params": sum(p.numel() for p in model.parameters())}
    return model.eval(), info
