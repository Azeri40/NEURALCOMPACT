"""Chart builders: log-axis handling, units, reference/prediction encoding, empty states."""

from __future__ import annotations

import math

from frontend.charts import PREDICTION_COLOR, REFERENCE_COLOR, positive_for_log
from frontend.charts.comparison import metric_bar_figure, run_colors
from frontend.charts.iv_curves import iv_figure, parity_figure, residual_figure, table_to_columns
from frontend.charts.loss import loss_figure
from frontend.charts.physics import physics_margin_figure
from frontend.charts.spice import csv_curve_figure, spice_bar_figure
from frontend.formatting import NOT_APPLICABLE, NOT_AVAILABLE, fmt_metric, fmt_value

COLUMNS = {
    "vgs": [0.0, 0.35, 0.7, 0.0, 0.35, 0.7],
    "vds": [0.05, 0.05, 0.05, 0.7, 0.7, 0.7],
    "i_ref": [0.0, 1e-7, 1e-4, -1e-12, 2e-7, 3e-4],
    "i_pred": [1e-12, 1.1e-7, 0.9e-4, float("nan"), 2.2e-7, 3.1e-4],
}


def test_positive_for_log_drops_zero_and_nonfinite_and_takes_abs():
    xs, ys, dropped = positive_for_log([1, 2, 3, 4], [0.0, -2e-9, float("inf"), 5e-6])
    assert xs == [2, 4] and ys == [2e-9, 5e-6] and dropped == 2


def test_iv_log_axis_has_no_nonpositive_values_and_units():
    fig = iv_figure(COLUMNS, sweep="transfer", log_y=True)
    assert fig.layout.yaxis.type == "log"
    assert "A" in fig.layout.yaxis.title.text and "V" in fig.layout.xaxis.title.text
    for trace in fig.data:
        assert all(y > 0 and math.isfinite(y) for y in trace.y)
    ref = [t for t in fig.data if t.name.startswith("reference")]
    pred = [t for t in fig.data if t.name.startswith("model")]
    assert ref and pred
    assert all(t.line.color == REFERENCE_COLOR and t.line.dash == "solid" for t in ref)
    assert all(t.line.color == PREDICTION_COLOR and t.line.dash == "dash" for t in pred)


def test_iv_linear_axis_preserves_sign():
    fig = iv_figure(COLUMNS, sweep="transfer", log_y=False)
    assert fig.layout.yaxis.type == "linear"
    assert any(y is not None and y < 0 for t in fig.data for y in t.y)


def test_iv_missing_columns_gives_empty_state():
    fig = iv_figure({"vgs": [1.0]}, sweep="transfer", log_y=True)
    assert "not available" in fig.layout.annotations[0].text


def test_residual_and_parity_skip_zero_reference():
    res = residual_figure(COLUMNS, sweep="transfer")
    assert len(res.data[0].x) == 4  # zero ref and NaN pred are skipped
    par = parity_figure(COLUMNS)
    assert all(v > 0 for v in par.data[1].x)


def test_table_to_columns_maps_non_numeric_to_none():
    cols = table_to_columns({"columns": ["a", "b"], "rows": [[1, "x"], [2.5, None]]})
    assert cols == {"a": [1, 2.5], "b": [None, None]}


def test_loss_figure_empty_and_log():
    assert "No training metrics" in loss_figure([]).layout.annotations[0].text
    fig = loss_figure([{"epoch": 1, "train_loss": 1.0, "val_loss": 0.0}, {"epoch": 2, "train_loss": 0.5, "val_loss": 0.4}])
    assert fig.layout.yaxis.type == "log"
    assert "omitted" in fig.layout.annotations[0].text


def test_physics_margin_uses_status_colors_and_skips_missing():
    checks = [
        {"label": "Zero current", "value": 1e-15, "tolerance": 1e-12, "status": "pass"},
        {"label": "Passivity", "value": None, "tolerance": 0.0, "status": "not_available"},
    ]
    fig = physics_margin_figure(checks)
    assert list(fig.data[0].x) == ["Zero current"]


def test_comparison_colors_follow_selection_not_rank():
    colors = run_colors(["b", "a"])
    assert colors["b"] != colors["a"]
    row = {"label": "RMSE", "unit": "A", "values": {"a": {"value": 2.0}, "b": {"value": None}}}
    fig = metric_bar_figure(row, ["b", "a"], {"a": "A", "b": "B"})
    assert len(fig.data) == 1 and fig.data[0].marker.color == colors["a"]


def test_spice_figures():
    fig = csv_curve_figure({"vin": [0, 0.5, 0.7], "vout": [0.7, 0.35, 0.0]}, "spice/inverter.csv")
    assert "Inverter" in fig.layout.title.text and fig.layout.xaxis.title.text == "Vin (V)"
    rows = [{"circuit": "inv", "model": "pcnn", "median_runtime_s": 0.2}, {"circuit": "inv", "model": "bsim_cmg", "median_runtime_s": 0.1}]
    bars = spice_bar_figure(rows, "median_runtime_s", title="t", y_title="s")
    assert bars.data[0].name == "bsim_cmg"  # reference first
    assert "not reported" in spice_bar_figure(rows, "convergence_rate", title="c", y_title="").layout.annotations[0].text


def test_formatting_never_turns_missing_into_zero():
    assert fmt_value(None, "A") == NOT_AVAILABLE
    assert fmt_value(float("nan"), "V") == NOT_AVAILABLE
    assert fmt_value(2.5e-6, "A") == "2.5 µA"
    assert fmt_value(0.0123, "fraction") == "1.23 %"
    assert fmt_metric({"status": "not_applicable", "value": None, "unit": "V"}) == NOT_APPLICABLE
