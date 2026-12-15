import numpy as np
import pytest

from neuralcompact.benchmark import metrics


def _subthreshold_device(ss_mv=80.0, vth=0.3):
    vg = np.linspace(-0.2, 0.9, 1101)
    # exponential below Vth, smooth into linear above: SS known exactly in subthreshold
    k = np.log(10) / (ss_mv * 1e-3)
    id_ = 1e-7 * np.log1p(np.exp(k * (vg - vth)))
    return vg, id_


def test_subthreshold_swing_recovers_known_value():
    vg, id_ = _subthreshold_device(ss_mv=80.0)
    assert abs(metrics.subthreshold_swing(vg, id_) - 80.0) < 0.5


def test_vth_constant_current():
    vg, id_ = _subthreshold_device(vth=0.3)
    # at vg = vth, id = 1e-7 * ln 2
    assert abs(metrics.vth_constant_current(vg, id_, 1e-7 * np.log(2)) - 0.3) < 1e-3


def test_dibl_sign_and_units():
    assert metrics.dibl(0.30, 0.26, 0.05, 0.85) == pytest.approx(50.0)


def test_log_rmse_is_in_decades():
    ref = np.array([1e-9, 1e-6, 1e-3])
    assert abs(metrics.log_rmse(ref * 10, ref) - 1.0) < 1e-12


def test_switching_voltages_on_ideal_loop():
    # low-G branch up to 1 V, switches at 0.7 V; high-G branch down to -1 V, resets at -0.6 V
    v = np.concatenate([np.linspace(0, 1, 101), np.linspace(1, -1, 201), np.linspace(-1, 0, 101)])
    g = np.where(np.arange(len(v)) < 70, 1e-5, 1e-3)
    reset = (np.arange(len(v)) >= 101 + 160)  # v reaches -0.6 on the down leg
    g = np.where(reset, 1e-5, g)
    sv = metrics.switching_voltages(v, g * v)
    assert abs(sv["v_set"] - 0.695) < 0.02
    assert abs(sv["v_reset"] - (-0.595)) < 0.02


def test_current_log_rmse_ignores_zero_vds_rows():
    """Plan 18.1: log-RMSE over Vds > 0. A tiny leak at Vds = 0 (reference exactly 0) must
    not dominate the accuracy number; it is reported by the zero-current physics check."""
    import sys

    from neuralcompact.pipeline import _fit_metrics
    from neuralcompact.templates import get_template

    tpl = get_template("finfet")
    ref = sys.modules["nc_device_templates.finfet"].synthetic_finfet
    data = tpl.load_data("synthetic")

    def leaky(X):  # perfect everywhere except a 1e-13 A leak at Vds = 0
        o = ref(X[:, 0], X[:, 1])
        y = np.stack([o[k] for k in tpl.outputs], 1)
        y[X[:, 1] == 0, 0] = 1e-13
        return y

    assert _fit_metrics(leaky, data, tpl.outputs)["ids"]["log_rmse_decades"] > 0.3
    assert _fit_metrics(leaky, data, tpl.outputs, "vds")["ids"]["log_rmse_decades"] < 1e-9
    assert tpl.benchmark(leaky, data)["fit"]["ids_log_rmse_decades"] < 1e-9
