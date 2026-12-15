"""Training / validation loss vs epoch (from metrics.jsonl via GET /runs/{id}/loss)."""

from __future__ import annotations

import plotly.graph_objects as go

from . import (
    PREDICTION_COLOR,
    REFERENCE_COLOR,
    add_source_note,
    base_layout,
    empty_figure,
    positive_for_log,
)


def loss_figure(points: list[dict], *, log_y: bool = True, run_id: str = "") -> go.Figure:
    if not points:
        return empty_figure("No training metrics recorded (metrics.jsonl not available).")
    epochs = [p["epoch"] for p in points]
    fig = go.Figure()
    dropped_total = 0
    for key, name, color, dash in (("train_loss", "Training loss", REFERENCE_COLOR, "solid"), ("val_loss", "Validation loss", PREDICTION_COLOR, "dash")):
        values = [p.get(key) for p in points]
        if all(v is None for v in values):
            continue
        xs, ys = (epochs, values) if not log_y else positive_for_log(epochs, values)[:2]
        if log_y:
            dropped_total += positive_for_log(epochs, values)[2]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", name=name, line={"color": color, "width": 2, "dash": dash},
                                 hovertemplate="epoch %{x}<br>%{y:.4e}<extra>" + name + "</extra>"))
    title = "Training and validation loss vs epoch"
    base_layout(fig, title=title, x_title="Epoch", y_title="Loss (as logged)", log_y=log_y)
    caption = f"Source: {run_id}/metrics.jsonl" + (f" · {dropped_total} non-positive values omitted on log axis" if dropped_total else "")
    add_source_note(fig, caption)
    return fig
