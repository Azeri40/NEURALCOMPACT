"""RRAM device template: I(V, w) + dw/dt(V, w), benchmarked by I-V loop prediction."""

from __future__ import annotations

from typing import Any

import numpy as np

from neuralcompact.benchmark import metrics
from neuralcompact.data.sources import load_csv
from neuralcompact.physics import checks
from neuralcompact.templates.base import DeviceData, DeviceTemplate, PredictFn

SYNTH = dict(g_on=1e-3, g_off=1e-5, a=2.0, v_on=0.8, v_off=-0.6, s=0.05, k_on=2e2, k_off=2e2)


def _softplus(x: np.ndarray) -> np.ndarray:
    return np.logaddexp(0.0, x)


def synthetic_rram(v: np.ndarray, w: np.ndarray, p: dict[str, float] = SYNTH) -> dict[str, np.ndarray]:
    """Smooth threshold-switching RRAM. NOT calibrated to any real device."""
    i = (w * p["g_on"] + (1 - w) * p["g_off"]) * np.sinh(p["a"] * v) / p["a"]
    dwdt = (p["k_on"] * _softplus((v - p["v_on"]) / p["s"]) ** 2 * (1 - w)
            - p["k_off"] * _softplus((p["v_off"] - v) / p["s"]) ** 2 * w)
    return {"i": i, "dwdt": dwdt}


def triangle_sweep(v_max: float, v_min: float, rate: float, points_per_volt: int,
                   cycles: int) -> tuple[np.ndarray, np.ndarray]:
    """0 -> v_max -> v_min -> 0, repeated. Returns (t, v)."""
    legs = [(0, v_max), (v_max, v_min), (v_min, 0)] * cycles
    v = np.concatenate([np.linspace(a, b, max(2, int(abs(b - a) * points_per_volt)), endpoint=False)
                        for a, b in legs] + [np.array([0.0])])
    dv = np.abs(np.diff(v, prepend=v[0]))
    t = np.cumsum(dv) / rate
    return t, v


def simulate_loop(rates_and_current, t: np.ndarray, v: np.ndarray, w0: float,
                  substeps: int = 10) -> tuple[np.ndarray, np.ndarray]:
    """Integrate dw/dt along a voltage waveform (RK2 with substeps, w clipped to [0, 1]).

    ``rates_and_current(v, w) -> (i, dwdt)`` works for both the reference device and a model.
    """
    w = np.empty_like(v)
    i = np.empty_like(v)
    w[0] = w0
    for k in range(len(v)):
        if k > 0:
            dt = (t[k] - t[k - 1]) / substeps
            wk = w[k - 1]
            for s in range(substeps):
                vs = v[k - 1] + (v[k] - v[k - 1]) * (s + 0.5) / substeps
                _, r1 = rates_and_current(np.array([vs]), np.array([wk]))
                _, r2 = rates_and_current(np.array([vs]), np.clip(np.array([wk + dt * r1[0]]), 0, 1))
                wk = float(np.clip(wk + 0.5 * dt * (r1[0] + r2[0]), 0.0, 1.0))
            w[k] = wk
        i[k] = rates_and_current(np.array([v[k]]), np.array([w[k]]))[0][0]
    return i, w


class Template(DeviceTemplate):
    def load_data(self, source: str | None = None, **options: Any) -> DeviceData:
        source = source or self.spec["data"]["default_source"]
        if source == "synthetic":
            g = self.spec["data"]["grid"]
            V, W = np.meshgrid(np.linspace(*g["v"][:2], int(g["v"][2])),
                               np.linspace(*g["w"][:2], int(g["w"][2])), indexing="ij")
            out = synthetic_rram(V.ravel(), W.ravel(), {**SYNTH, **options})
            X = np.stack([V.ravel(), W.ravel()], 1)
            Y = np.stack([out["i"], out["dwdt"]], 1)
            meta = {"params": {**SYNTH, **options}}
        elif source == "dataset":
            path = self.root / options.get("path", self.spec["data"]["sources"]["dataset"]["path"])
            cols = load_csv(path, self.inputs + self.outputs)
            X = np.stack([cols[c] for c in self.inputs], 1)
            Y = np.stack([cols[c] for c in self.outputs], 1)
            meta = {}
        else:
            raise ValueError(f"unknown source '{source}'")
        return DeviceData(X, Y, self.inputs, self.outputs, source, meta)

    def _reference_loop(self, data: DeviceData):
        sw = self.spec["data"]["sweep"]
        t, v = triangle_sweep(sw["v_max"], sw["v_min"], sw["rate_V_per_s"],
                              sw["points_per_volt"], sw["cycles"])
        if "params" not in data.meta:
            # TODO: for measured data, load the measured loop (t, v, i) instead.
            raise NotImplementedError("reference loop needed: add measured sweep to the dataset")
        p = data.meta["params"]

        def ref(vv, ww):
            o = synthetic_rram(vv, ww, p)
            return o["i"], o["dwdt"]

        i_ref, w_ref = simulate_loop(ref, t, v, sw["w0"])
        return t, v, i_ref, w_ref

    def _loop_foms(self, v: np.ndarray, i: np.ndarray) -> dict[str, float]:
        sv = metrics.switching_voltages(v, i)
        return {"v_set_V": sv["v_set"], "v_reset_V": sv["v_reset"],
                "on_off_ratio": metrics.on_off_ratio(v, i, self.spec["benchmark"]["v_read"]),
                "hysteresis_area": metrics.hysteresis_area(v, i)}

    def benchmark(self, predict: PredictFn, data: DeviceData) -> dict[str, Any]:
        t, v, i_ref, w_ref = self._reference_loop(data)

        def model(vv, ww):
            y = predict(np.stack([vv, ww], 1))
            return y[:, 0], y[:, 1]

        i_pred, w_pred = simulate_loop(model, t, v, self.spec["data"]["sweep"]["w0"])
        Y = predict(data.X)
        w_grid = np.linspace(0, 1, 21)
        v_dense = np.linspace(data.col("v").min(), data.col("v").max(), 400)
        i_scale = float(np.abs(data.col("i")).max())
        zero = predict(np.stack([np.zeros_like(w_grid), w_grid], 1))[:, 0]
        return {
            "fit": {
                "loop_i_log_rmse_decades": metrics.log_rmse(i_pred, i_ref),
                "loop_state_rmse": metrics.rmse(w_pred, w_ref),
                "grid_i_log_rmse_decades": metrics.log_rmse(Y[:, 0], data.col("i")),
                "grid_dwdt_relative_rmse": metrics.relative_rmse(Y[:, 1], data.col("dwdt")),
            },
            "physics": [
                {"check": "zero_current_at_zero_bias", "value": float(np.abs(zero).max()),
                 "tol": 1e-6 * i_scale, "passed": bool(np.abs(zero).max() <= 1e-6 * i_scale),
                 "note": "max |I(V=0, w)| over w in [0, 1]"},
                checks.odd_symmetry(lambda X: predict(np.stack([X[:, 0], np.full(len(X), 0.5)], 1)),
                                    v_dense[v_dense > 0][:, None], 0, rel_tol=1e-2),
                checks.smoothness(predict, np.stack([v_dense, np.full_like(v_dense, 0.5)], 1), 0, 0),
            ],
            "figures_of_merit": metrics.fom_error(self._loop_foms(v, i_ref), self._loop_foms(v, i_pred)),
            "loop": {"v": v[::4].tolist(), "i_reference": i_ref[::4].tolist(),
                     "i_model": i_pred[::4].tolist()},
        }
