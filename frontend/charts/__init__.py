"""Plotly chart builders. Pure functions: data in, ``go.Figure`` out (unit-testable).

Colour rules (validated with the dataviz palette validator, light surface #ffffff):
* categorical series use a fixed slot order, never cycled; colour follows the
  entity (run / curve), not its rank;
* reference data is always slot 1 (blue, solid), model prediction slot 2
  (orange, dashed + markers), so identity is never carried by colour alone;
* every chart has a legend for >= 2 series and the UI offers a table view
  (relief for slots below 3:1 contrast).
"""

from __future__ import annotations

import math
from collections.abc import Iterable

import plotly.graph_objects as go

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
REFERENCE_COLOR = SERIES[0]
PREDICTION_COLOR = SERIES[1]
INK = "#171717"
MUTE = "#6b6b6b"
GRID = "#ecece6"
STATUS = {"pass": "#008a17", "fail": "#ec4647", "not_available": "#9c9c9c", "not_applicable": "#c8c8c8"}


def base_layout(fig: go.Figure, *, title: str, x_title: str, y_title: str, log_y: bool = False, height: int = 380) -> go.Figure:
    fig.update_layout(
        title={"text": title, "font": {"size": 15, "color": INK}, "x": 0, "xanchor": "left"},
        height=height,
        margin={"l": 60, "r": 20, "t": 50, "b": 105},
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        font={"family": "sans-serif", "color": INK, "size": 12},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.0, "xanchor": "right", "x": 1.0},
        hovermode="x unified",
    )
    fig.update_xaxes(title=x_title, gridcolor=GRID, zeroline=False, linecolor="#d9dbd6", ticks="outside", tickcolor="#d9dbd6")
    fig.update_yaxes(title=y_title, gridcolor=GRID, zeroline=False, linecolor="#d9dbd6", type="log" if log_y else "linear",
                     exponentformat="e" if log_y else "SI", dtick=1 if log_y else None)  # decade ticks only on log axes
    return fig


def positive_for_log(xs: Iterable[float | None], ys: Iterable[float | None]) -> tuple[list[float], list[float], int]:
    """|y| for a log axis, dropping zero and non-finite points. Returns (x, |y|, n_dropped)."""
    out_x: list[float] = []
    out_y: list[float] = []
    dropped = 0
    for x, y in zip(xs, ys, strict=False):
        if x is None or y is None or not math.isfinite(y) or y == 0:
            dropped += 1
            continue
        out_x.append(x)
        out_y.append(abs(y))
    return out_x, out_y, dropped


def add_source_note(fig: go.Figure, text: str) -> None:
    """Provenance line under the plot, below the x-axis title."""
    fig.add_annotation(text=text, showarrow=False, xref="paper", yref="paper", x=0, y=-0.3, yanchor="top",
                       font={"size": 10, "color": MUTE}, xanchor="left")


def empty_figure(message: str, height: int = 260) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=message, showarrow=False, font={"color": MUTE, "size": 13}, xref="paper", yref="paper", x=0.5, y=0.5)
    fig.update_layout(height=height, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff", xaxis={"visible": False}, yaxis={"visible": False},
                      margin={"l": 10, "r": 10, "t": 10, "b": 10})
    return fig
