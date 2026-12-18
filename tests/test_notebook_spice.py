import pytest

from neuralcompact.export.notebook import portable
from neuralcompact.spice.notebooks import measure


def test_peak_normalized_error():
    assert measure([0, -2], [1e-7, -2]) == pytest.approx(5e-8)


@pytest.mark.parametrize("output", [[], [1], [1, float("nan")], [float("inf"), 2]])
def test_incomplete_simulation(output):
    with pytest.raises(ValueError):
        measure([1, 2], output)


def test_legacy_differential_capacitance():
    source = "module pimlp_cmos;\n    // Charge-conserving Meyer\n    I(g,s) <+ ddt(qg);"
    model = portable(source)
    assert "cgg * ddt(V(g,s)-0.5*V(d,s))" in model
    assert "ddt(qg)" not in model
    assert portable(model) == model


def test_legacy_mtj_startup():
    source = """  electrical mx_n, my_n, mz_n;
    // Read normalized
    mx = V(mx_n);
    // Tunneling
    // SO(2)
"""
    model = portable(source)
    assert "ln(tan(0.5*theta0))" in model
    assert "I(polar) <+ V(polar)" in model
    assert "mx_n" not in model
    assert portable(model) == model
