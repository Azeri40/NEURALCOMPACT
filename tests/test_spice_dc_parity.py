"""The OpenVAF-compiled model, simulated in ngspice, must match the Python model at DC."""

import pytest

from neuralcompact.export.verilog_a import to_verilog_a
from neuralcompact.spice.convergence import _tool
from neuralcompact.spice.dc_parity import spice_dc_parity
from neuralcompact.templates import get_template
from tests.test_verilog_a_parity import _finfet, _params


def _check(params, tpl, va=None):
    va = va or to_verilog_a(params, tpl.inputs, tpl.outputs, tpl.spec["export"])
    return spice_dc_parity(va, params, tpl.inputs, tpl.outputs, tpl.spec["export"],
                           tpl.spec["data"]["sweep"])

needs_tools = pytest.mark.skipif(
    not (_tool("OPENVAF_BIN", "openvaf") and _tool("NGSPICE_BIN", "ngspice")),
    reason="openvaf and ngspice not installed")

@needs_tools
def test_finfet_ngspice_matches_numpy_predict():
    tpl, _, transforms = _finfet()
    res = _check(_params(2, [16, 16], transforms), tpl)
    assert res["passed"], res
    assert res["n_points"] == 111 * 17

@needs_tools
def test_ngspice_catches_tampered_module():
    tpl, _, transforms = _finfet()
    params = _params(2, [8], transforms)
    va = to_verilog_a(params, tpl.inputs, tpl.outputs, tpl.spec["export"])
    w = f"{params['layers'][0]['W'][0][0]:.12e}"
    bad = va.replace(w, f"{params['layers'][0]['W'][0][0] * 1.01:.12e}", 1)
    assert not _check(params, tpl, bad)["passed"]

def test_skipped_without_tools(monkeypatch):
    monkeypatch.setenv("OPENVAF_BIN", "no-such-openvaf")
    tpl, _, transforms = _finfet()
    assert _check(_params(2, [8], transforms), tpl)["status"] == "skipped"

def test_state_variable_device_is_skipped():
    tpl = get_template("rram")
    transforms = [tpl.spec["model"]["output_transforms"].get(o, "linear") for o in tpl.outputs]
    params = _params(len(tpl.inputs), [8], transforms, hard_zero=())
    assert _check(params, tpl)["status"] == "skipped"
