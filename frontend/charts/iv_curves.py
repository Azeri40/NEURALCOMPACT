"""I–V curves: predicted vs reference (linear/log), residuals and parity plot.

Data contract (docs/ali/integration_contracts.md): ``curves/iv_transfer.csv`` and
``curves/iv_output.csv`` with columns ``vgs, vds, i_ref, i_pred`` in volts and
amperes. On a log axis we plot ``|Id|`` (signed current is preserved on the
linear axis); zero/non-finite points are dropped and counted, never clipped to
an artificial floor.
"""

from __future__ import annotations

import math

import plotly.graph_objects as go

from . import (
    PREDICTION_COLOR,
    REFERENCE_COLOR,
    SERIES,
    add_source_note,
    base_layout,
    empty_figure,
    positive_for_log,
)

REQUIRED = ("vgs", "vds", "i_ref", "i_pred")


def table_to_columns(table: dict) -> dict[str, list]:
    """TableResponse → {column: values}."""
    columns = table.get("columns", [])
    out: dict[str, list] = {c: [] for c in columns}
    for row in table.get("rows", []):
        for name, value in zip(columns, row, strict=False):
            out[name].append(value if isinstance(value, (int, float)) else None)
    return out


def has_iv_columns(columns: dict[str, list]) -> bool:
    return all(c in columns for c in REQUIRED)


def iv_figure(columns: dict[str, list], *, sweep: str, log_y: bool, run_id: str = "") -> go.Figure:
    """``sweep='transfer'``: x=Vgs, one curve family per Vds; ``'output'``: x=Vds, family per Vgs."""
    if not has_iv_columns(columns):
        return empty_figure("I–V curve data not available (expects columns vgs, vds, i_ref, i_pred).")
    x_key, group_key = ("vgs", "vds") if sweep == "transfer" else ("vds", "vgs")
    groups: dict[float, list[int]] = {}
    for index, g in enumerate(columns[group_key]):
        if g is not None:
            groups.setdefault(round(g, 6), []).append(index)
    fig = go.Figure()
    dropped = 0
    for slot, (level, indices) in enumerate(sorted(groups.items())[:4]):
        xs = [columns[x_key][i] for i in indices]
        # Model first, reference drawn on top so the solid reference line is never hidden.
        for key, label, color, dash, mode in (
            ("i_pred", "model", PREDICTION_COLOR, "dash", "lines+markers"),
            ("i_ref", "reference", REFERENCE_COLOR, "solid", "lines"),
        ):
            ys = [columns[key][i] for i in indices]
            if log_y:
                px, py, n = positive_for_log(xs, ys)
                dropped += n
            else:
                px, py = xs, ys
            name = f"{label} · {group_key.capitalize()}={level:g} V"
            fig.add_trace(
                go.Scatter(
                    x=px, y=py, mode=mode, name=name,
                    line={"color": color, "width": 2.5 if key == "i_ref" else 2, "dash": dash},
                    marker={"size": 8, "symbol": ["circle", "square", "diamond", "triangle-up"][slot], "maxdisplayed": 14},
                    opacity=1.0 - 0.18 * slot,
                    hovertemplate=f"{x_key.capitalize()}=%{{x:.3f}} V<br>{'|Id|' if log_y else 'Id'}=%{{y:.4e}} A<extra>{name}</extra>",
                )
            )
    y_title = "|Id| (A), log scale" if log_y else "Id (A)"
    title = ("Transfer characteristic Id–Vgs" if sweep == "transfer" else "Output characteristic Id–Vds") + (" (log)" if log_y else " (linear)")
    base_layout(fig, title=title, x_title=f"{x_key.capitalize()} (V)", y_title=y_title, log_y=log_y, height=420)
    fig.update_layout(hovermode="closest")
    note = f"Source: {run_id} · reference solid, model dashed+markers"
    if dropped:
        note += f" · {dropped} zero/non-finite points omitted on log axis"
    add_source_note(fig, note)
    return fig


def residual_figure(columns: dict[str, list], *, sweep: str) -> go.Figure:
    """Relative error (i_pred − i_ref)/|i_ref| in percent, where |i_ref| > 0."""
    if not has_iv_columns(columns):
        return empty_figure("Residuals not available.")
    x_key = "vgs" if sweep == "transfer" else "vds"
    xs, ys = [], []
    for x, ref, pred in zip(columns[x_key], columns["i_ref"], columns["i_pred"], strict=False):
        if None in (x, ref, pred) or ref == 0 or not math.isfinite(ref) or not math.isfinite(pred):
            continue
        xs.append(x)
        ys.append((pred - ref) / abs(ref) * 100)
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="markers", marker={"color": SERIES[0], "size": 8}, name="relative error",
                               hovertemplate=f"{x_key}=%{{x:.3f}} V<br>%{{y:.3f}} %<extra></extra>"))
    fig.add_hline(y=0, line={"color": "#9c9c9c", "width": 1})
    return base_layout(fig, title="Relative error of the model vs reference", x_title=f"{x_key.capitalize()} (V)", y_title="(Ipred − Iref)/|Iref| (%)", height=320)


def parity_figure(columns: dict[str, list]) -> go.Figure:
    """Predicted vs reference |I| on log–log axes with the identity line."""
    if not has_iv_columns(columns):
        return empty_figure("Parity plot not available.")
    pairs = [(abs(r), abs(p)) for r, p in zip(columns["i_ref"], columns["i_pred"], strict=False)
             if r is not None and p is not None and r != 0 and p != 0 and math.isfinite(r) and math.isfinite(p)]
    if not pairs:
        return empty_figure("No non-zero points for a parity plot.")
    refs, preds = zip(*pairs, strict=False)
    lo, hi = min(min(refs), min(preds)), max(max(refs), max(preds))
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[lo, hi], y=[lo, hi], mode="lines", name="ideal (y = x)", line={"color": "#9c9c9c", "width": 1, "dash": "dot"}))
    fig.add_trace(go.Scatter(x=refs, y=preds, mode="markers", name="bias points", marker={"color": SERIES[0], "size": 8, "opacity": 0.7},
                             hovertemplate="|Iref|=%{x:.3e} A<br>|Ipred|=%{y:.3e} A<extra></extra>"))
    base_layout(fig, title="Predicted vs reference current", x_title="|Iref| (A)", y_title="|Ipred| (A)", log_y=True, height=380)
    fig.update_xaxes(type="log", exponentformat="e")
    fig.update_layout(hovermode="closest")
    return fig
