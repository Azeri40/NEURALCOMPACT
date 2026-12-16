"""Torch-free inference over exported model params.

Handles ``CompactMLP.export_params()``, ``PCNNHard.export_params()`` and the classical
baselines (``poly_ridge``: numpy only; ``lgbm``: needs the lightgbm package).

The web API uses this to serve stored models without installing PyTorch.
"""

from __future__ import annotations

from typing import Any

import numpy as np

ACTIVATIONS = {"tanh": np.tanh, "softplus": lambda a: np.log1p(np.exp(a)),
               "silu": lambda a: a / (1 + np.exp(-a)), "relu": lambda a: np.maximum(a, 0.0)}


def _as_arrays(layers: list[dict[str, Any]]) -> list[tuple[np.ndarray, np.ndarray]]:
    """JSON lists -> (W^T, b) arrays, once per model instead of on every call."""
    return [(np.asarray(l["W"], dtype=float).T.copy(), np.asarray(l["b"], dtype=float))
            for l in layers]


def _mlp_forward(layers: list[tuple[np.ndarray, np.ndarray]], act, h: np.ndarray) -> np.ndarray:
    for k, (Wt, b) in enumerate(layers):
        h = h @ Wt + b
        if k < len(layers) - 1:
            h = act(h)
    return h


def _pcnn_predict(params: dict[str, Any]):
    """Forward pass of ``PCNNHard.export_params()``: Ids = Vds * exp(h_sym(a, b))."""
    act = ACTIVATIONS[params["activation"]]
    c = params["current"]
    layers = _as_arrays(c["layers"])
    aux = numpy_predict(params["aux"]) if params.get("aux") else None

    def predict(X: np.ndarray) -> np.ndarray:
        X = np.atleast_2d(np.asarray(X, dtype=float))
        vgs, vds = X[:, c["vgs_index"]], X[:, c["vds_index"]]
        a = (vgs - c["v_mean"]) / c["v_std"]
        b = (vgs - vds - c["v_mean"]) / c["v_std"]
        if c.get("symmetric", True):  # h(a, b) and h(b, a) in one batched pass
            ab = np.concatenate([np.stack([a, b], 1), np.stack([b, a], 1)])
            g2 = _mlp_forward(layers, act, ab)[:, 0]
            g = 0.5 * (g2[:len(X)] + g2[len(X):])
        else:
            g = _mlp_forward(layers, act, np.stack([a, b], 1))[:, 0]
        y = np.empty((len(X), params["n_outputs"]))
        y[:, c["output_index"]] = vds * np.exp(g * c["z_std"] + c["z_mean"])
        if aux is not None:
            y[:, params["aux_outputs"]] = aux(X)
        return y

    predict.zero_offsets = {}
    return predict


def numpy_predict(params: dict[str, Any]):
    """Pure-numpy forward pass from exported params (used by the API without torch)."""
    if params.get("type") == "pcnn_hard":
        return _pcnn_predict(params)
    if params.get("type") in ("poly_ridge", "lgbm"):
        from neuralcompact.training.baselines import baseline_predict

        return baseline_predict(params)
    act = ACTIVATIONS[params["activation"]]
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
