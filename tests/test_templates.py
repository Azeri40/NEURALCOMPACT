"""Every template must load, generate data, and benchmark its own reference perfectly."""

import sys

import numpy as np
import pytest

from neuralcompact.templates import get_template, list_templates


def test_registry_finds_templates():
    names = set(list_templates())
    assert {"finfet", "rram"} <= names
    assert "_template" not in names


@pytest.mark.parametrize("name", sorted(list_templates()))
def test_summary_and_data(name):
    tpl = get_template(name)
    s = tpl.summary()
    assert s["inputs"] and s["outputs"]
    data = tpl.load_data()
    assert data.X.shape[1] == len(tpl.inputs)
    assert np.isfinite(data.Y).all()


def test_finfet_reference_benchmarks_itself():
    tpl = get_template("finfet")
    mod = sys.modules["nc_device_templates.finfet"]
    data = tpl.load_data()

    def predict(X):
        o = mod.synthetic_finfet(X[:, 0], X[:, 1])
        return np.stack([o[k] for k in tpl.outputs], 1)

    rep = tpl.benchmark(predict, data)
    assert rep["fit"]["ids_log_rmse_decades"] < 1e-9
    assert all(c["passed"] for c in rep["physics"])
    fom = rep["figures_of_merit"]
    assert 70 < fom["ss_mV_per_dec"]["reference"] < 85  # n = 1.3 -> ~77.5 mV/dec
    assert fom["dibl_mV_per_V"]["reference"] > 0
    assert fom["vth_lin_V"]["rel_error"] < 1e-3


def test_rram_reference_loop():
    tpl = get_template("rram")
    mod = sys.modules["nc_device_templates.rram"]
    data = tpl.load_data()

    def predict(X):
        o = mod.synthetic_rram(X[:, 0], X[:, 1])
        return np.stack([o["i"], o["dwdt"]], 1)

    rep = tpl.benchmark(predict, data)
    fom = rep["figures_of_merit"]
    assert rep["fit"]["loop_i_log_rmse_decades"] == 0.0
    assert 0.6 < fom["v_set_V"]["reference"] < 0.9
    assert -0.8 < fom["v_reset_V"]["reference"] < -0.4
    assert fom["on_off_ratio"]["reference"] > 10


ASAP7_SNIPPET = """* HSPICE card fragment in the ASAP7 layout
.model nmos_rvt nmos level = 72
+version = 107             bulkmod = 1               igcmod  = 1
+eot     = 1e-009          hfin    = 3.2e-008        eotbox  = 1.4e-007
.model pmos_rvt pmos level = 72
+eot     = 1e-009          hfin    = 3.2e-008
"""


def test_asap7_card_conversion():
    get_template("finfet")
    conv = sys.modules["nc_device_templates.finfet"].asap7_to_ngspice
    card = conv(ASAP7_SNIPPET, "nmos_rvt", {"hfin": 40e-9, "igcmod": 0})
    assert card.startswith(".model nmos1 bsimcmg_va type=1")
    assert "hfin = 4e-08" in card and "igcmod = 0" in card
    assert "eotbox  = 1.4e-007" in card and "pmos" not in card  # only `eot` alone is touched
    assert "type=-1" in conv(ASAP7_SNIPPET, "pmos_rvt")
    with pytest.raises(ValueError):
        conv(ASAP7_SNIPPET, "nmos_lvt")
