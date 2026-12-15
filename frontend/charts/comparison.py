"""Model comparison charts (grouped bars per metric; colour follows the run, never its rank)."""

from __future__ import annotations

import plotly.graph_objects as go

from . import SERIES, base_layout, empty_figure


def run_colors(run_ids: list[str]) -> dict[str, str]:
    """Stable colour per run in the order the user selected them (max 8 = palette size)."""
    return {run_id: SERIES[i % len(SERIES)] for i, run_id in enumerate(run_ids[: len(SERIES)])}


def metric_bar_figure(row: dict, run_ids: list[str], labels: dict[str, str], *, log_y: bool = False) -> go.Figure:
    values = row["values"]
    present = [r for r in run_ids if values.get(r, {}).get("value") is not None]
    if not present:
        return empty_figure(f"{row['label']}: not available for the selected runs.", height=220)
    colors = run_colors(run_ids)
    fig = go.Figure()
    for run_id in present:
        fig.add_trace(go.Bar(x=[labels[run_id]], y=[values[run_id]["value"]], name=labels[run_id],
                             marker={"color": colors[run_id], "cornerradius": 4},
                             hovertemplate=f"{run_id}<br>%{{y:.4e}} {row.get('unit') or ''}<extra></extra>"))
    unit = f" ({row['unit']})" if row.get("unit") else ""
    base_layout(fig, title=row["label"], x_title="", y_title=f"value{unit}", log_y=log_y, height=300)
    fig.update_layout(showlegend=False, bargap=0.35, hovermode="closest")
    return fig
