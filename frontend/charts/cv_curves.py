"""C–V curves (P1). Contract: ``curves/cv.csv`` with ``vgs`` and capacitance columns (F)."""

from __future__ import annotations

import plotly.graph_objects as go

from . import SERIES, base_layout, empty_figure


def cv_figure(columns: dict[str, list]) -> go.Figure:
    if "vgs" not in columns:
        return empty_figure("C–V data not available for this run (P1 charge model).")
    fig = go.Figure()
    for slot, name in enumerate([c for c in columns if c != "vgs"][:6]):
        dash = "dash" if "pred" in name else "solid"
        fig.add_trace(go.Scatter(x=columns["vgs"], y=columns[name], mode="lines", name=name, line={"color": SERIES[slot], "width": 2, "dash": dash}))
    return base_layout(fig, title="Capacitance vs gate voltage", x_title="Vgs (V)", y_title="C (F)")
