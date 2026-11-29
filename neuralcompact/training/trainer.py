"""Training loop: data loss in latent space + weighted physics penalties."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import torch

from neuralcompact.physics.constraints import PENALTIES
from neuralcompact.templates.base import DeviceData, DeviceTemplate

from .models import CompactMLP


def build_model(template: DeviceTemplate, model_cfg: dict[str, Any]) -> CompactMLP:
    outputs = template.outputs
    transforms = [model_cfg.get("output_transforms", {}).get(o, "linear") for o in outputs]
    hard_zero = [outputs.index(o) for o in model_cfg.get("hard_zero_outputs", [])]
    return CompactMLP(
        n_in=len(template.inputs), n_out=len(outputs),
        hidden=list(model_cfg.get("hidden", [64, 64])),
        activation=model_cfg.get("activation", "tanh"),
        output_transforms=transforms, hard_zero_outputs=hard_zero,
        asinh_floor_rel=float(model_cfg.get("asinh_floor_rel", 1e-9)),
    ).double()


def train(template: DeviceTemplate, train_data: DeviceData, val_data: DeviceData,
          model_cfg: dict[str, Any], train_cfg: dict[str, Any]) -> tuple[CompactMLP, dict[str, Any]]:
    seed = int(train_cfg.get("seed", 0))
    torch.manual_seed(seed)
    np.random.seed(seed)

    model = build_model(template, model_cfg)
    model.fit_normalisation(train_data.X, train_data.Y)

    X = torch.as_tensor(train_data.X, dtype=torch.float64)
    Z = model.to_latent(torch.as_tensor(train_data.Y, dtype=torch.float64)).detach()
    Xv = torch.as_tensor(val_data.X, dtype=torch.float64)
    Zv = model.to_latent(torch.as_tensor(val_data.Y, dtype=torch.float64)).detach()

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
            xb, zb = X[idx], Z[idx]
            loss = torch.mean((model.latent(xb) - zb) ** 2)
            for fn, cfg in penalties:
                loss = loss + float(cfg["weight"]) * fn(model.scaled, xb, cfg, ctx)
            opt.zero_grad()
            loss.backward()
            opt.step()
        sched.step()
        if epoch % max(1, int(train_cfg.get("log_every", 50))) == 0 or epoch == int(train_cfg.get("epochs", 500)) - 1:
            model.eval()
            with torch.no_grad():
                val = float(torch.mean((model.latent(Xv) - Zv) ** 2))
            history.append({"epoch": epoch, "train_loss": float(loss.detach()), "val_latent_mse": val})

    info = {"history": history, "train_seconds": time.perf_counter() - t0,
            "n_params": sum(p.numel() for p in model.parameters())}
    return model.eval(), info
