"""Torch-free inference over ``CompactMLP.export_params()`` dicts.

The web API uses this to serve stored models without installing PyTorch.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def numpy_predict(params: dict[str, Any]):
    """Pure-numpy forward pass from exported params (used by the API without torch)."""
    act = {"tanh": np.tanh, "softplus": lambda a: np.log1p(np.exp(a)),
           "silu": lambda a: a / (1 + np.exp(-a))}[params["activation"]]
    layers = [(np.asarray(l["W"]), np.asarray(l["b"])) for l in params["layers"]]
    xm, xs = np.asarray(params["x_mean"]), np.asarray(params["x_std"])
    zm, zs = np.asarray(params["z_mean"]), np.asarray(params["z_std"])
    ys = np.asarray(params["y_scale"])
    tr = params["output_transforms"]

    def raw(X: np.ndarray) -> np.ndarray:
        h = (X - xm) / xs
        for k, (W, b) in enumerate(layers):
            h = h @ W.T + b
            if k < len(layers) - 1:
                h = act(h)
        z = h * zs + zm
        u = np.stack([np.sinh(z[:, j]) if t == "asinh" else z[:, j] for j, t in enumerate(tr)], 1)
        return u * ys

    y0 = raw(np.zeros((1, len(xm))))[0]

    def predict(X: np.ndarray) -> np.ndarray:
        y = raw(np.atleast_2d(np.asarray(X, dtype=float)))
        hz = params.get("hard_zero_outputs") or []
        if hz:
            y[:, hz] -= y0[hz]
        return y

    predict.zero_offsets = {j: float(y0[j]) for j in params.get("hard_zero_outputs") or []}
    return predict
