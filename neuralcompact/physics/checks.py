"""Post-training physics checks (numpy). These are reported in every benchmark.

The training-time counterparts (differentiable penalties) live in ``constraints.py``.
"""

from __future__ import annotations

import numpy as np

from neuralcompact.templates.base import PredictFn


def zero_current_at_zero_bias(predict: PredictFn, n_inputs: int, current_idx: list[int],
                              tol: float = 1e-12) -> dict:
    """All terminal currents must vanish when every terminal voltage is zero."""
    y = predict(np.zeros((1, n_inputs)))[0]
    worst = float(np.max(np.abs(y[current_idx])))
    return {"check": "zero_current_at_zero_bias", "value": worst, "tol": tol, "passed": worst <= tol}


def zero_current_at_zero_vds(predict: PredictFn, vgs: np.ndarray, vgs_idx: int, vds_idx: int,
                             n_inputs: int, current_idx: int, tol: float = 1e-12) -> dict:
    """Drain current must vanish at Vds = 0 for EVERY gate voltage, not only at Vgs = 0.

    (Ids at Vgs = 0 and Vds > 0 is the off-current, which is physically non-zero; that is
    not tested here.)
    """
    X = np.zeros((len(vgs), n_inputs))
    X[:, vgs_idx] = vgs
    X[:, vds_idx] = 0.0
    worst = float(np.max(np.abs(predict(X)[:, current_idx])))
    return {"check": "zero_current_at_zero_vds", "value": worst, "tol": tol,
            "passed": worst <= tol}


def gummel_symmetry(predict: PredictFn, X: np.ndarray, vgs_idx: int, vds_idx: int,
                    current_idx: int, rel_tol: float = 1e-9) -> dict:
    """Source/drain symmetry of a 3-terminal FET: Ids(Vgs, Vds) = -Ids(Vgs - Vds, -Vds).

    Swapping source and drain turns Vgs into Vgd = Vgs - Vds and Vds into -Vds. Reported as
    max |Ids + Ids_swapped| / max |Ids| over the given bias points.
    """
    X = np.asarray(X, dtype=float)
    Xs = X.copy()
    Xs[:, vgs_idx] = X[:, vgs_idx] - X[:, vds_idx]
    Xs[:, vds_idx] = -X[:, vds_idx]
    i = predict(X)[:, current_idx]
    i_swapped = predict(Xs)[:, current_idx]
    err = float(np.max(np.abs(i + i_swapped)) / (np.max(np.abs(i)) or 1.0))
    return {"check": "gummel_symmetry", "value": err, "tol": rel_tol, "passed": err <= rel_tol}


def smoothness(predict: PredictFn, sweep: np.ndarray, sweep_idx: int, out_idx: int,
               max_sign_changes: int = 2) -> dict:
    """Derivatives must be continuous: count sign flips of the 2nd derivative (ringing) and
    report the largest jump in the 1st derivative relative to its range."""
    y = predict(sweep)[:, out_idx]
    x = sweep[:, sweep_idx]
    d1 = np.gradient(y, x)
    d2 = np.gradient(d1, x)
    sign_changes = int(np.sum(np.diff(np.sign(d2[np.abs(d2) > 1e-9 * np.abs(d2).max()])) != 0))
    jump = float(np.max(np.abs(np.diff(d1))) / (np.ptp(d1) or 1.0))
    return {
        "check": "smoothness",
        "d2_sign_changes": sign_changes,
        "max_rel_d1_jump": jump,
        "passed": sign_changes <= max_sign_changes and jump < 0.2,
    }


def charge_conservation(predict: PredictFn, X: np.ndarray, charge_idx: list[int],
                        tol: float = 1e-20) -> dict:
    """Sum of terminal charges must be zero at every bias point."""
    q = predict(X)[:, charge_idx]
    worst = float(np.max(np.abs(q.sum(axis=1))))
    return {"check": "charge_conservation", "value": worst, "tol": tol, "passed": worst <= tol}


def odd_symmetry(predict: PredictFn, X: np.ndarray, out_idx: int, rel_tol: float = 1e-3) -> dict:
    """I(-V) = -I(V) for symmetric two-terminal devices at a fixed internal state."""
    y_pos = predict(X)[:, out_idx]
    y_neg = predict(-X)[:, out_idx]
    err = float(np.max(np.abs(y_pos + y_neg)) / (np.max(np.abs(y_pos)) or 1.0))
    return {"check": "odd_symmetry", "value": err, "tol": rel_tol, "passed": err <= rel_tol}
