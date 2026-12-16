"""The exported Hard-PCNN (Verilog-A) must compute the same function as the PyTorch model.

Reference = the PyTorch model in float64. Three stand-ins are checked against it:
numpy_predict (torch-free inference), the generated Verilog-A text evaluated in numpy, and
the OpenVAF-compiled module simulated in ngspice. The exported text must also keep the two
properties the architecture guarantees: zero current at Vds = 0 and source/drain symmetry.
"""

import numpy as np
import pytest
import torch

from neuralcompact.export.parity import check_parity, eval_verilog_a
from neuralcompact.export.verilog_a import to_verilog_a
from neuralcompact.inference import numpy_predict
from neuralcompact.spice.convergence import _tool
from neuralcompact.spice.dc_parity import spice_dc_parity
from neuralcompact.templates import get_template
from neuralcompact.training.pcnn import PCNNHard

# Bias grid with negative Vds too, so the symmetric half of the device is exercised.
_VG, _VD = np.meshgrid(np.linspace(-0.2, 0.9, 23), np.linspace(-0.8, 0.8, 17))
X = np.column_stack([_VG.ravel(), _VD.ravel()])


def _model(activation="tanh", symmetric=True, seed=0):
    """Random-weight PCNN with the scaler fitted on synthetic FinFET data (as in training)."""
    tpl = get_template("finfet")
    torch.manual_seed(seed)
    m = PCNNHard(tpl.inputs, tpl.outputs, [16, 16], activation=activation, symmetric=symmetric,
                 aux_transforms=tpl.spec["model"]["output_transforms"])
    data = tpl.load_data("synthetic")
    m.fit_normalisation(data.X, data.Y)
    with torch.no_grad():  # non-zero biases, so the test doesn't pass on a lucky all-zero layer
        for p in m.parameters():
            p.add_(0.1 * torch.randn_like(p))
    return tpl, m.double().eval()


def _torch_ids(m, X):
    with torch.no_grad():
        return m(torch.as_tensor(X, dtype=torch.float64))[:, m.j_cur].numpy()


def _va_ids(va, X):
    return eval_verilog_a(va, {"V(g,s)": X[:, 0], "V(d,s)": X[:, 1]})["y0"]


def _rel(a, ref):
    return float(np.max(np.abs(a - ref)) / np.max(np.abs(ref)))


@pytest.mark.parametrize("activation", ["tanh", "silu", "relu"])  # relu = ablation A7
def test_exported_current_matches_torch_float64(activation):
    tpl, m = _model(activation)
    params = m.export_params()
    va = to_verilog_a(params, tpl.inputs, tpl.outputs, tpl.spec["export"])
    ref = _torch_ids(m, X)
    assert _rel(numpy_predict(params)(X)[:, 0], ref) <= 1e-12
    assert _rel(_va_ids(va, X), ref) <= 1e-6
    # Same text vs numpy_predict through the shared checker, all outputs (ids + charges).
    res = check_parity(params, tpl.inputs, tpl.outputs, tpl.spec["export"], X)
    assert res["passed"], res["max_rel_error"]


def test_exported_current_is_zero_at_zero_vds():
    tpl, m = _model()
    va = to_verilog_a(m.export_params(), tpl.inputs, tpl.outputs, tpl.spec["export"])
    vgs = np.linspace(-0.2, 0.9, 111)
    assert np.all(_va_ids(va, np.column_stack([vgs, np.zeros_like(vgs)])) == 0.0)


def test_exported_current_is_source_drain_symmetric():
    # Swapping source and drain: Ids(Vgs, Vds) = -Ids(Vgs - Vds, -Vds).
    tpl, m = _model()
    va = to_verilog_a(m.export_params(), tpl.inputs, tpl.outputs, tpl.spec["export"])
    swapped = np.column_stack([X[:, 0] - X[:, 1], -X[:, 1]])
    assert _rel(_va_ids(va, X), -_va_ids(va, swapped)) <= 1e-12


def test_unsymmetrised_ablation_exports_and_matches():
    # Ablation A3 (symmetric=False): no symmetry promised, but the export must still be exact.
    tpl, m = _model(symmetric=False)
    params = m.export_params()
    va = to_verilog_a(params, tpl.inputs, tpl.outputs, tpl.spec["export"])
    assert "ba0_0" not in va
    assert _rel(_va_ids(va, X), _torch_ids(m, X)) <= 1e-6


def test_tampered_pcnn_module_is_caught():
    tpl, m = _model()
    params = m.export_params()
    va = to_verilog_a(params, tpl.inputs, tpl.outputs, tpl.spec["export"])
    w = params["current"]["layers"][0]["W"][0][0]
    bad = va.replace(f"{w:.12e}", f"{w * 1.01:.12e}", 1)
    assert bad != va
    assert not check_parity(params, tpl.inputs, tpl.outputs, tpl.spec["export"], X,
                            va_text=bad)["passed"]


@pytest.mark.skipif(not (_tool("OPENVAF_BIN", "openvaf") and _tool("NGSPICE_BIN", "ngspice")),
                    reason="openvaf and ngspice not installed")
def test_ngspice_pcnn_matches_torch_float64():
    tpl, m = _model()
    params = m.export_params()
    va = to_verilog_a(params, tpl.inputs, tpl.outputs, tpl.spec["export"])
    sweep = {"vgs": [-0.2, 0.9, 23], "vds": [-0.8, 0.8, 17]}  # both Vds signs, includes Vds = 0
    res = spice_dc_parity(va, params, tpl.inputs, tpl.outputs, tpl.spec["export"], sweep)
    assert res["passed"], res
    assert res["n_points"] == 23 * 17
    # spice_dc_parity compares against numpy_predict; tie that to torch on the same grid.
    assert _rel(numpy_predict(params)(X)[:, 0], _torch_ids(m, X)) <= 1e-12
