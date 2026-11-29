"""Standard fit-error metrics and device figures of merit (numpy only).

All extraction routines take 1-D sweep arrays sorted by the swept voltage.
"""

from __future__ import annotations

import numpy as np

_TINY = 1e-30


# --------------------------------------------------------------------------- fit error
def rmse(pred: np.ndarray, ref: np.ndarray) -> float:
    return float(np.sqrt(np.mean((pred - ref) ** 2)))


def relative_rmse(pred: np.ndarray, ref: np.ndarray) -> float:
    """RMSE normalised by the reference range (dimensionless)."""
    span = float(np.ptp(ref)) or 1.0
    return rmse(pred, ref) / span


def log_rmse(pred: np.ndarray, ref: np.ndarray, floor: float = 1e-15) -> float:
    """RMSE of log10|I| in decades; the right measure for currents spanning many decades."""
    lp = np.log10(np.maximum(np.abs(pred), floor))
    lr = np.log10(np.maximum(np.abs(ref), floor))
    return rmse(lp, lr)


def max_relative_error(pred: np.ndarray, ref: np.ndarray, floor: float = 1e-12) -> float:
    return float(np.max(np.abs(pred - ref) / np.maximum(np.abs(ref), floor)))


# --------------------------------------------------------------------------- MOSFET / FinFET FoMs
def vth_constant_current(vg: np.ndarray, id_: np.ndarray, i_crit: float) -> float:
    """Threshold voltage by the constant-current method (log-interpolated)."""
    logi = np.log10(np.maximum(np.abs(id_), _TINY))
    target = np.log10(i_crit)
    above = np.nonzero(logi >= target)[0]
    if len(above) == 0 or above[0] == 0:
        return float("nan")
    k = above[0]
    x0, x1, y0, y1 = vg[k - 1], vg[k], logi[k - 1], logi[k]
    return float(x0 + (target - y0) * (x1 - x0) / (y1 - y0))


def vth_max_gm(vg: np.ndarray, id_: np.ndarray, vd: float) -> float:
    """Threshold voltage by linear extrapolation at max transconductance (linear region)."""
    gm = np.gradient(id_, vg)
    k = int(np.argmax(gm))
    return float(vg[k] - id_[k] / gm[k] - vd / 2.0)


def subthreshold_swing(vg: np.ndarray, id_: np.ndarray, i_low: float = 1e-11,
                       i_high: float | None = None) -> float:
    """Minimum subthreshold swing in mV/decade over the window [i_low, i_high]."""
    absid = np.abs(id_)
    i_high = i_high if i_high is not None else 1e-2 * float(absid.max())
    logi = np.log10(np.maximum(absid, _TINY))
    dlog = np.gradient(logi, vg)
    mask = (absid >= i_low) & (absid <= i_high) & (dlog > 0)
    if not mask.any():
        return float("nan")
    return float(1e3 / dlog[mask].max())


def dibl(vth_lin: float, vth_sat: float, vd_lin: float, vd_sat: float) -> float:
    """Drain-induced barrier lowering in mV/V."""
    return float(1e3 * (vth_lin - vth_sat) / (vd_sat - vd_lin))


def ion_ioff(vg: np.ndarray, id_: np.ndarray, v_on: float, v_off: float = 0.0) -> dict[str, float]:
    i_on = float(np.interp(v_on, vg, np.abs(id_)))
    i_off = float(np.interp(v_off, vg, np.abs(id_)))
    return {"ion": i_on, "ioff": i_off, "ion_ioff": i_on / max(i_off, _TINY)}


# --------------------------------------------------------------------------- RRAM / memristor FoMs
def switching_voltages(v: np.ndarray, i: np.ndarray, min_abs_v: float | None = None) -> dict[str, float]:
    """Set / reset voltages from a bipolar I-V loop: the steepest rise in log-conductance while
    sweeping up on V>0 (set) and the steepest drop while sweeping down on V<0 (reset).
    Points with |V| < min_abs_v (default 10% of max |V|) are ignored: G = I/V is ill-defined there."""
    min_abs_v = 0.1 * float(np.abs(v).max()) if min_abs_v is None else min_abs_v
    g = np.abs(i) / np.maximum(np.abs(v), 1e-12)
    dlogg = np.diff(np.log10(np.maximum(g, _TINY)))
    vm = 0.5 * (v[1:] + v[:-1])
    dv = np.diff(v)
    out = {"v_set": float("nan"), "v_reset": float("nan")}
    up = (vm > min_abs_v) & (dv > 0)
    down = (vm < -min_abs_v) & (dv < 0)
    if up.any():
        out["v_set"] = float(vm[up][np.argmax(dlogg[up])])
    if down.any():
        out["v_reset"] = float(vm[down][np.argmin(dlogg[down])])
    return out


def on_off_ratio(v: np.ndarray, i: np.ndarray, v_read: float) -> float:
    """High/low conductance ratio at the read voltage across the branches of a full loop."""
    near = np.abs(v - v_read) < 0.02 * max(float(np.ptp(v)), 1e-9) + 1e-12
    g = np.abs(i[near]) / np.maximum(np.abs(v[near]), 1e-12)
    if len(g) < 2:
        return float("nan")
    return float(g.max() / max(g.min(), _TINY))


def hysteresis_area(v: np.ndarray, i: np.ndarray) -> float:
    """Signed area enclosed by the I-V loop (shoelace on the trajectory)."""
    return float(0.5 * np.sum(v[:-1] * i[1:] - v[1:] * i[:-1]))


def fom_error(ref: dict[str, float], pred: dict[str, float]) -> dict[str, dict[str, float]]:
    """Side-by-side table of reference vs model FoMs with absolute and relative error."""
    table = {}
    for k, r in ref.items():
        p = pred.get(k, float("nan"))
        table[k] = {
            "reference": r,
            "model": p,
            "abs_error": abs(p - r),
            "rel_error": abs(p - r) / abs(r) if r not in (0, 0.0) and np.isfinite(r) else float("nan"),
        }
    return table
