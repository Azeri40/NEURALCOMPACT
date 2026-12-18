"""verify_external: a hand-written Verilog-A model + an external predict function, through ngspice."""

import json

import pytest

from neuralcompact.spice.convergence import _tool
from neuralcompact.spice.verify_external import export_cfg_for, main

VA = """`include "disciplines.vams"
module toyfet(d, g, s);
  inout d, g, s;
  electrical d, g, s;
  real vgs, vds;
  analog begin
    vgs = V(g, s);
    vds = V(d, s);
    I(d, s) <+ 1.0e-6 * tanh(vds / 0.1) * exp(4.0 * vgs);
  end
endmodule
"""

PREDICT = """import numpy as np
def predict(X):
    return {scale} * 1.0e-6 * np.tanh(X[:, 1] / 0.1) * np.exp(4.0 * X[:, 0])
"""

needs_tools = pytest.mark.skipif(
    not (_tool("OPENVAF_BIN", "openvaf") and _tool("NGSPICE_BIN", "ngspice")),
    reason="openvaf and ngspice not installed")


def _run(tmp_path, monkeypatch, scale):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "toy.va").write_text(VA)
    (tmp_path / "pred.py").write_text(PREDICT.format(scale=scale))
    code = main(["--va", "toy.va", "--predict", "pred.py:predict", "--vgs", "0", "0.8", "9",
                 "--vds", "-0.2", "0.8", "11", "--skip-benchmark"])
    report = next((tmp_path / "runs").glob("verify-ext-toyfet-*/parity_report.json"))
    return code, json.loads(report.read_text())["spice_dc_parity"]


def test_export_cfg_reads_module_and_ports():
    cfg = export_cfg_for(VA)
    assert cfg["module"] == "toyfet" and cfg["ports"] == ["d", "g", "s"]
    with pytest.raises(SystemExit):
        export_cfg_for(VA.replace("(d, g, s);", "(a, b);", 1))


@needs_tools
def test_matching_model_passes(tmp_path, monkeypatch):
    code, res = _run(tmp_path, monkeypatch, 1.0)
    assert code == 0 and res["passed"], res
    assert res["n_points"] == 9 * 11


@needs_tools
def test_mismatching_model_fails(tmp_path, monkeypatch):
    code, res = _run(tmp_path, monkeypatch, 1.01)
    assert code == 1 and not res["passed"]
