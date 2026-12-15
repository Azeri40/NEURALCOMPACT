"""Physics constraint results and Gummel symmetry plot."""

from __future__ import annotations

import plotly.graph_objects as go

from . import SERIES, STATUS, base_layout, empty_figure, positive_for_log


def physics_margin_figure(checks: list[dict]) -> go.Figure:
    """|value| / tolerance per check on a log axis (1 = at tolerance). Only checks with both numbers."""
    rows = [c for c in checks if c.get("value") is not None and c.get("tolerance") not in (None, 0)]
    if not rows:
        return empty_figure("No physics check reports both a measured value and a tolerance.")
    labels, ratios, colors, texts = [], [], [], []
    for check in rows:
        ratio = abs(check["value"]) / abs(check["tolerance"])
        labels.append(check["label"])
        ratios.append(ratio if ratio > 0 else None)
        colors.append(STATUS.get(check["status"], STATUS["not_available"]))
        texts.append(check["status"].upper())
    xs, ys, dropped = positive_for_log(range(len(ratios)), ratios)
    fig = go.Figure(go.Bar(x=[labels[i] for i in xs], y=ys, marker={"color": [colors[i] for i in xs], "cornerradius": 4},
                           text=[texts[i] for i in xs], textposition="outside",
                           hovertemplate="%{x}<br>|value|/tolerance = %{y:.3e}<extra></extra>"))
    fig.add_hline(y=1, line={"color": "#171717", "width": 1, "dash": "dash"}, annotation_text="tolerance", annotation_position="top left")
    base_layout(fig, title="Measured value relative to tolerance", x_title="", y_title="|value| / tolerance (log)", log_y=True, height=340)
    if dropped:
        fig.add_annotation(text=f"{dropped} check(s) with value exactly 0 are not drawn (see table)", showarrow=False,
                           xref="paper", yref="paper", x=0, y=-0.4, font={"size": 10, "color": "#6b6b6b"}, xanchor="left")
    return fig


def gummel_figure(columns: dict[str, list]) -> go.Figure:
    """GST curves from a CSV with an ``vx`` column and one or more derivative columns."""
    if "vx" not in columns:
        return empty_figure("Gummel symmetry curve data not available (expects column vx).")
    fig = go.Figure()
    for slot, name in enumerate([c for c in columns if c != "vx"][:4]):
        fig.add_trace(go.Scatter(x=columns["vx"], y=columns[name], mode="lines", name=name, line={"color": SERIES[slot], "width": 2}))
    return base_layout(fig, title="Gummel symmetry test (Vd = +Vx, Vs = −Vx)", x_title="Vx (V)", y_title="as recorded")
