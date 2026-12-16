"""Training-time physics losses for M3 (soft-PINN) and M5 (Sobolev), team plan 13.1-13.3.

M3 soft-PINN: penalties instead of architecture
    The network is the plain MLP (M2); physics only enters through the loss. Every training
    step draws fresh *collocation points* C uniformly in the box spanned by the training
    inputs; they need no labels, so physics is enforced even between and beyond data points.

        L_phys = lambda_0 * mean_C  s(Vgs, 0)^2                               I(Vds = 0) = 0
               + lambda_s * mean_C [ s(Vgs, Vds) + s(Vgs - Vds, -Vds) ]^2      Gummel symmetry
               + lambda_m * mean_C ReLU(-ds/dVgs)^2                           Id rises with Vgs

    with s = asinh(Ids / I0) / sigma_z: the same signed-log latent the MLP is trained in,
    divided by its training spread, and ds/dVgs measured per standard deviation of Vgs. So
    every term is dimensionless and O(1), and lambda = 0.1 means "a tenth of the data loss
    scale" for every term, whatever the device's current level (the plan's "physical scale").
    asinh is odd and increasing, so s(x) + s(x') = 0 exactly when I(x) = -I(x'), and
    ds/dVgs >= 0 exactly when dI/dVgs >= 0: the penalties vanish iff the physics holds.

    Warm start (``start``, ``ramp``; same schedule as M5): the penalties are off for the first
    half of training and ramp in over 10 % of the epochs. Measured on synthetic FinFET with
    lambda = 0.01: symmetry and I(Vds=0) penalties alone are harmless even from epoch 0, but
    the derivative-based monotonicity penalty from epoch 0 wrecked the fit (test 1.09 dec vs
    0.064 for the MLP): at initialisation derivative penalties are large and noisy and push
    the net somewhere bad before it fits the data. With the warm start all three together
    gave 0.037-0.048 dec (3 seeds) and cut the symmetry violation ~70x. lambda = 1 is too
    strong (symmetry alone then costs ~8x in validation loss).

M5 Sobolev training (Czarnecki et al., NeurIPS 2017)
    SPICE's Newton solver uses gm = dI/dVgs and gds = dI/dVds, so we also fit those:

        L_sob = mean [ (gm_hat - gm) / (|gm| + eps_gm) ]^2 + mean [ (gds_hat - gds) / (|gds| + eps_gds) ]^2

    gm_hat, gds_hat come from autograd with create_graph=True (the loss is differentiated
    again by backward()). The reference gm, gds are central finite differences on the
    *training* rows only: along Vgs at fixed Vds, and along Vds at fixed Vgs. Using all rows
    would let a held-out curve leak into training through its neighbours' derivatives.
    eps = eps_rel * max|g| keeps the relative error finite where g -> 0.
    Schedule: L_sob is a fine-tuning stage. It is off for the first ``start`` (default 50 %)
    of the epochs and then ramps up linearly over ``ramp`` (10 %). Switched on from epoch 0,
    it is ~100x the data loss at initialisation (relative derivative errors of a random net
    are huge), training chases derivatives before the current itself is right and gets stuck:
    on synthetic FinFET 2 of 3 seeds ended ~1 decade off. With exact (not finite-difference)
    reference derivatives the failure was the same, so the cause is the loss balance.
    Caveat: finite differences are only as good as the grid. With 0.05 V Vds steps the
    synthetic gds reference is off by up to ~40 % at low Vds (gm on the 0.01 V Vgs grid: < 2 %).
    For BSIM-CMG data the reference should come from ngspice .op (exact gm, gds).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import torch

from neuralcompact.templates.base import DeviceData

DEFAULT_SOFT = {"zero_vds": 0.01, "symmetry": 0.01, "monotonic": 0.01, "points": 512,
                "start": 0.5, "ramp": 0.1}


def ramp_factor(epoch: int, epochs: int, start: float, ramp: float) -> float:
    """0 before ``start`` x epochs, then linear up to 1 over ``ramp`` x epochs."""
    t = epoch / max(epochs, 1)
    if t < start:
        return 0.0
    return min(1.0, (t - start) / ramp) if ramp > 0 else 1.0
DEFAULT_SOBOLEV = {"weight": 0.05, "eps_rel": 1e-3, "start": 0.5, "ramp": 0.1}


def model_current(model: torch.nn.Module, x: torch.Tensor, j: int) -> torch.Tensor:
    """Physical drain current (A) for either architecture."""
    return model.current(x) if hasattr(model, "current") else model(x)[:, j]


# ----------------------------------------------------------------------------- M3 soft-PINN
class SoftPhysics:
    """Callable ``soft(model) -> weighted L_phys`` on fresh collocation points each call."""

    def __init__(self, cfg: dict[str, Any], X_train: np.ndarray, j: int, i_vgs: int, i_vds: int):
        cfg = {**DEFAULT_SOFT, **(cfg or {})}
        self.w = {k: float(cfg[k]) for k in ("zero_vds", "symmetry", "monotonic")}
        self.points = int(cfg["points"])
        self.start, self.ramp = float(cfg["start"]), float(cfg["ramp"])
        self.lo = torch.as_tensor(X_train.min(0), dtype=torch.float64)
        self.hi = torch.as_tensor(X_train.max(0), dtype=torch.float64)
        self.j, self.i_vgs, self.i_vds = j, i_vgs, i_vds

    @property
    def active(self) -> bool:
        return any(w > 0 for w in self.w.values())

    def s(self, model: torch.nn.Module, x: torch.Tensor) -> torch.Tensor:
        """asinh latent of the current, in units of its training spread."""
        i = model_current(model, x, self.j)
        return torch.asinh(i / model.y_scale[self.j]) / model.z_std[self.j]

    def collocation(self) -> torch.Tensor:
        u = torch.rand(self.points, len(self.lo), dtype=torch.float64)
        return self.lo + u * (self.hi - self.lo)

    def terms(self, model: torch.nn.Module, xc: torch.Tensor | None = None
              ) -> dict[str, torch.Tensor]:
        """Unweighted penalty values (also used to *measure* violations after training)."""
        xc = self.collocation() if xc is None else xc
        out: dict[str, torch.Tensor] = {}
        if self.w["zero_vds"] > 0:
            x0 = xc.clone()
            x0[:, self.i_vds] = 0.0
            out["zero_vds"] = (self.s(model, x0) ** 2).mean()
        if self.w["symmetry"] > 0:
            xm = xc.clone()  # source and drain swapped: Vgs -> Vgs - Vds = Vgd, Vds -> -Vds
            xm[:, self.i_vgs] = xc[:, self.i_vgs] - xc[:, self.i_vds]
            xm[:, self.i_vds] = -xc[:, self.i_vds]
            out["symmetry"] = ((self.s(model, xc) + self.s(model, xm)) ** 2).mean()
        if self.w["monotonic"] > 0:
            xg = xc.detach().clone().requires_grad_(True)
            (g,) = torch.autograd.grad(self.s(model, xg).sum(), xg, create_graph=True)
            slope = g[:, self.i_vgs] * model.x_std[self.i_vgs]  # per std of Vgs
            on = xc[:, self.i_vds] > 0
            out["monotonic"] = (torch.relu(-slope[on]) ** 2).mean() if bool(on.any()) \
                else xc.new_zeros(())
        return out

    def factor_at(self, epoch: int, epochs: int) -> float:
        """Schedule multiplier for this epoch (warm start, see the module docstring)."""
        return ramp_factor(epoch, epochs, self.start, self.ramp)

    def __call__(self, model: torch.nn.Module) -> torch.Tensor:
        return sum(self.w[k] * v for k, v in self.terms(model).items())


# ----------------------------------------------------------------------------- M5 Sobolev
def reference_derivatives(data: DeviceData, current: str = "ids", vgs: str = "vgs",
                          vds: str = "vds", decimals: int = 9
                          ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Finite-difference gm, gds on the rows of ``data`` (pass the training split only).

    Returns (gm, gds, gm_mask, gds_mask). A row gets a derivative when its sweep line (all
    other inputs fixed) has at least two distinct points; otherwise its mask is False.
    ``np.gradient`` is second-order central inside a line (also for uneven spacing, e.g.
    around a held-out curve) and first-order one-sided at the two ends.
    """
    X = np.round(data.X, decimals)
    current_y = data.col(current)
    out = []
    for name in (vgs, vds):
        k = data.input_names.index(name)
        g = np.zeros(len(X))
        ok = np.zeros(len(X), bool)
        others = np.delete(X, k, axis=1)
        _, line = np.unique(others, axis=0, return_inverse=True)
        for lid in np.unique(line):
            rows = np.where(line.ravel() == lid)[0]
            rows = rows[np.argsort(X[rows, k])]
            v = X[rows, k]
            if len(rows) < 2 or np.any(np.diff(v) == 0):
                continue
            g[rows] = np.gradient(current_y[rows], v)
            ok[rows] = True
        out += [g, ok]
    gm, gm_ok, gds, gds_ok = out
    return gm, gds, gm_ok, gds_ok


class Sobolev:
    """``sob.loss(model, x, idx)``: L_sob on training rows ``idx`` (x = X_train[idx])."""

    def __init__(self, cfg: dict[str, Any], train: DeviceData, current: str, vgs: str, vds: str):
        cfg = {**DEFAULT_SOBOLEV, **(cfg or {})}
        self.weight = float(cfg["weight"])
        self.start, self.ramp = float(cfg["start"]), float(cfg["ramp"])
        self.j = train.output_names.index(current)
        self.i_vgs, self.i_vds = train.input_names.index(vgs), train.input_names.index(vds)
        gm, gds, gm_ok, gds_ok = reference_derivatives(train, current, vgs, vds)
        t = lambda a: torch.as_tensor(a, dtype=torch.float64)
        self.gm, self.gds, self.gm_ok, self.gds_ok = t(gm), t(gds), t(gm_ok), t(gds_ok)
        rel = float(cfg["eps_rel"])
        self.eps_gm = rel * float(np.abs(gm[gm_ok]).max()) if gm_ok.any() else 1.0
        self.eps_gds = rel * float(np.abs(gds[gds_ok]).max()) if gds_ok.any() else 1.0

    def weight_at(self, epoch: int, epochs: int) -> float:
        """beta for this epoch: 0 until ``start`` x epochs, then a linear ramp to ``weight``
        over ``ramp`` x epochs (fractions of the run). See the module docstring."""
        return self.weight * ramp_factor(epoch, epochs, self.start, self.ramp)

    def predicted(self, model: torch.nn.Module, x: torch.Tensor
                  ) -> tuple[torch.Tensor, torch.Tensor]:
        x = x.detach().clone().requires_grad_(True)
        (g,) = torch.autograd.grad(model_current(model, x, self.j).sum(), x, create_graph=True)
        return g[:, self.i_vgs], g[:, self.i_vds]

    def loss(self, model: torch.nn.Module, x: torch.Tensor, idx: torch.Tensor) -> torch.Tensor:
        gm_hat, gds_hat = self.predicted(model, x)
        total = x.new_zeros(())
        for hat, ref, ok, eps in ((gm_hat, self.gm[idx], self.gm_ok[idx], self.eps_gm),
                                  (gds_hat, self.gds[idx], self.gds_ok[idx], self.eps_gds)):
            r = (hat - ref) / (ref.abs() + eps)
            total = total + (r ** 2 * ok).sum() / ok.sum().clamp_min(1.0)
        return total
