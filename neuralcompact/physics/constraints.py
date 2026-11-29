"""Differentiable physics penalties added to the training loss (PyTorch).

Each penalty takes the (output-scaled) model function and a batch of inputs and returns a scalar tensor. Which
penalties run, and their weights, come from the ``constraints`` list in ``template.yaml``:

    constraints:
      - {type: zero_current_at_zero_bias, weight: 1.0, outputs: [ids]}
      - {type: smoothness, weight: 1.0e-3, inputs: [vgs, vds]}
      - {type: charge_conservation, weight: 1.0, outputs: [qg, qd, qs]}

To add a constraint: write a function with the signature below and register it in
``PENALTIES``. Hard constraints that can be built into the architecture (e.g. subtracting
f(0) so I(0)=0 exactly) are preferable to penalties; see ``training/models.py``.
"""

from __future__ import annotations

from typing import Any, Callable

import torch

# f maps physical inputs to outputs divided by a per-output scale, so penalty magnitudes are
# comparable across devices (currents in A, charges in C).
Model = Callable[[torch.Tensor], torch.Tensor]


def zero_current_at_zero_bias(f: Model, x: torch.Tensor, cfg: dict[str, Any],
                              ctx: dict[str, Any]) -> torch.Tensor:
    """Currents vanish at zero bias. With ``zero_inputs: [v]`` only those columns are zeroed
    and the rest (e.g. an internal state variable) keep their batch values."""
    idx = ctx["output_index"](cfg.get("outputs"))
    if cfg.get("zero_inputs"):
        x0 = x.detach().clone()
        x0[:, ctx["input_index"](cfg["zero_inputs"])] = 0.0
    else:
        x0 = torch.zeros(1, x.shape[1], dtype=x.dtype, device=x.device)
    return (f(x0)[:, idx] ** 2).mean()


def smoothness(f: Model, x: torch.Tensor, cfg: dict[str, Any],
               ctx: dict[str, Any]) -> torch.Tensor:
    """Penalise large second derivatives of the outputs w.r.t. the listed inputs."""
    in_idx = ctx["input_index"](cfg.get("inputs"))
    x = x.detach().requires_grad_(True)
    y = f(x).sum(dim=1)
    (g,) = torch.autograd.grad(y.sum(), x, create_graph=True)
    total = x.new_zeros(())
    for i in in_idx:
        (h,) = torch.autograd.grad(g[:, i].sum(), x, create_graph=True)
        total = total + (h[:, i] ** 2).mean()
    return total


def charge_conservation(f: Model, x: torch.Tensor, cfg: dict[str, Any],
                        ctx: dict[str, Any]) -> torch.Tensor:
    idx = ctx["output_index"](cfg.get("outputs"))
    return (f(x)[:, idx].sum(dim=1) ** 2).mean()


def odd_symmetry(f: Model, x: torch.Tensor, cfg: dict[str, Any],
                 ctx: dict[str, Any]) -> torch.Tensor:
    """I(-v, s) = -I(v, s): only the listed inputs are negated (e.g. voltage, not state)."""
    in_idx = ctx["input_index"](cfg.get("inputs"))
    out_idx = ctx["output_index"](cfg.get("outputs"))
    xn = x.clone()
    xn[:, in_idx] = -xn[:, in_idx]
    return ((f(x)[:, out_idx] + f(xn)[:, out_idx]) ** 2).mean()


Penalty = Callable[[Model, torch.Tensor, dict[str, Any], dict[str, Any]], torch.Tensor]

PENALTIES: dict[str, Penalty] = {
    "zero_current_at_zero_bias": zero_current_at_zero_bias,
    "smoothness": smoothness,
    "charge_conservation": charge_conservation,
    "odd_symmetry": odd_symmetry,
}
