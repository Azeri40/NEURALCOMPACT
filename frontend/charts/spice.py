"""SPICE results: generic curves (DC, inverter VTC, ring oscillator) and benchmark bars."""

from __future__ import annotations

import plotly.graph_objects as go

from . import SERIES, base_layout, empty_figure

AXIS_LABELS = {
    "vgs": "Vgs (V)", "vds": "Vds (V)", "vin": "Vin (V)", "vout": "Vout (V)", "v_out": "Vout (V)",
    "time": "time (s)", "t": "time (s)", "id": "Id (A)", "i": "I (A)", "v": "V (V)",
}
TITLES = {"dc.csv": "DC sweep (ngspice)", "inverter.csv": "Inverter voltage-transfer characteristic", "ro11.csv": "Ring oscillator (11 stages) waveform",
          "ro21.csv": "Ring oscillator (21 stages) waveform"}


def csv_curve_figure(columns: dict[str, list], artifact: str) -> go.Figure:
    """First column on x, up to four further numeric columns as lines."""
    names = list(columns)
    if len(names) < 2:
        return empty_figure(f"{artifact}: needs at least two columns.")
    x_key = names[0]
    fig = go.Figure()
    for slot, name in enumerate(names[1:5]):
        if all(v is None for v in columns[name]):
            continue
        fig.add_trace(go.Scatter(x=columns[x_key], y=columns[name], mode="lines", name=name, line={"color": SERIES[slot], "width": 2}))
    title = TITLES.get(artifact.rsplit("/", 1)[-1], artifact)
    y_title = AXIS_LABELS.get(names[1].lower(), names[1]) if len(names) == 2 else "value (see legend)"
    return base_layout(fig, title=title, x_title=AXIS_LABELS.get(x_key.lower(), x_key), y_title=y_title)


def spice_bar_figure(rows: list[dict], field: str, *, title: str, y_title: str) -> go.Figure:
    """Grouped bars: circuit on x, one colour per compact model (reference first)."""
    usable = [r for r in rows if r.get(field) is not None]
    if not usable:
        return empty_figure(f"{title}: not reported in spice_report.json.", height=240)
    models = sorted({r["model"] for r in usable}, key=lambda m: (m.lower() not in {"bsim_cmg", "bsim-cmg", "reference"}, m))
    fig = go.Figure()
    for slot, model in enumerate(models[:8]):
        sub = [r for r in usable if r["model"] == model]
        fig.add_trace(go.Bar(x=[r["circuit"] for r in sub], y=[r[field] for r in sub], name=model,
                             marker={"color": SERIES[slot], "cornerradius": 4}))
    base_layout(fig, title=title, x_title="circuit", y_title=y_title, height=320)
    fig.update_layout(barmode="group", bargap=0.3, hovermode="closest")
    return fig
