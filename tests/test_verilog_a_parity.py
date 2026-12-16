"""Verilog-A export must compute the same function as the Python model (no torch needed)."""

import itertools

import numpy as np
import pytest

from neuralcompact.export.parity import check_parity, eval_verilog_a
from neuralcompact.export.verilog_a import to_verilog_a
from neuralcompact.templates import get_template


def _params(n_in, hidden, transforms, activation="tanh", hard_zero=(0,), seed=0):
    rng = np.random.default_rng(seed)
    sizes = [n_in, *hidden, len(transforms)]
    layers = [{"W": rng.normal(0, 1 / np.sqrt(a), (b, a)).tolist(), "b": rng.normal(0, 0.1, b).tolist()}
              for a, b in itertools.pairwise(sizes)]
    return {"activation": activation, "layers": layers,
            "x_mean": rng.normal(0.3, 0.1, n_in).tolist(), "x_std": rng.uniform(0.2, 0.5, n_in).tolist(),
            "z_mean": rng.normal(0, 1, len(transforms)).tolist(),
            "z_std": rng.uniform(0.5, 2, len(transforms)).tolist(),
            "y_scale": [1e-6 if t == "asinh" else 1e-16 for t in transforms],
            "output_transforms": list(transforms), "hard_zero_outputs": list(hard_zero)}


def _finfet():
    tpl = get_template("finfet")
    vgs, vds = np.meshgrid(np.linspace(-0.2, 0.9, 23), np.linspace(0.0, 0.8, 9))
    X = np.column_stack([vgs.ravel(), vds.ravel()])
    transforms = [tpl.spec["model"]["output_transforms"][o] for o in tpl.outputs]
    return tpl, X, transforms


@pytest.mark.parametrize("activation", ["tanh", "softplus", "silu"])
def test_finfet_export_matches_numpy_predict(activation):
    tpl, X, transforms = _finfet()
    params = _params(2, [16, 16], transforms, activation)
    res = check_parity(params, tpl.inputs, tpl.outputs, tpl.spec["export"], X)
    assert res["passed"], res["max_rel_error"]
    assert res["n_points"] == len(X)


def test_hard_zero_survives_export():
    tpl, _, transforms = _finfet()
    params = _params(2, [8], transforms)
    va = to_verilog_a(params, tpl.inputs, tpl.outputs, tpl.spec["export"])
    y = eval_verilog_a(va, {"V(g,s)": np.zeros(1), "V(d,s)": np.zeros(1)})
    assert abs(y["y0"][0]) < 1e-18  # ids(0, 0) == 0 up to the 12-digit offset rounding


def test_tampered_module_is_caught():
    tpl, X, transforms = _finfet()
    params = _params(2, [8], transforms)
    va = to_verilog_a(params, tpl.inputs, tpl.outputs, tpl.spec["export"])
    w = f"{params['layers'][0]['W'][0][0]:.12e}"
    bad = va.replace(w, f"{params['layers'][0]['W'][0][0] * 1.01:.12e}", 1)
    res = check_parity(params, tpl.inputs, tpl.outputs, tpl.spec["export"], X, va_text=bad)
    assert not res["passed"]


def test_rram_internal_node_probe():
    tpl = get_template("rram")
    transforms = [tpl.spec["model"]["output_transforms"].get(o, "linear") for o in tpl.outputs]
    params = _params(len(tpl.inputs), [8], transforms, hard_zero=())
    X = np.column_stack([np.linspace(-1, 1, 21), np.linspace(0, 1, 21)])
    assert check_parity(params, tpl.inputs, tpl.outputs, tpl.spec["export"], X)["passed"]


def test_non_arithmetic_text_is_rejected():
    with pytest.raises(ValueError):
        eval_verilog_a("    y0 = __import__('os');", {})
