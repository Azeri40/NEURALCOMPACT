"""Metric tables and tiles built only from API MetricValue objects."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from ..formatting import NOT_APPLICABLE, NOT_AVAILABLE, fmt_metric, fmt_value
from .provenance import provenance_text


def metrics_frame(metrics: list[dict[str, Any]], *, with_reference: bool = False) -> pd.DataFrame:
    rows = []
    for m in metrics:
        row = {"Metric": m["label"], "Value": fmt_metric(m), "Unit": m.get("unit") or ""}
        if with_reference:
            row["Reference"] = fmt_value(m.get("reference_value"), m.get("unit")) if m.get("status") != "not_applicable" else NOT_APPLICABLE
            row["|Δ|"] = fmt_value(m.get("abs_error"), m.get("unit")) if m.get("abs_error") is not None else NOT_AVAILABLE
            row["Rel. error"] = f"{m['rel_error'] * 100:.3g} %" if m.get("rel_error") is not None else "—"
            row["Reference model"] = m.get("reference_model") or "—"
        row["Source"] = provenance_text(m.get("provenance")).replace("`", "")
        rows.append(row)
    return pd.DataFrame(rows)


def metric_table(metrics: list[dict[str, Any]], *, with_reference: bool = False) -> None:
    if not metrics:
        st.caption(NOT_AVAILABLE)
        return
    st.dataframe(metrics_frame(metrics, with_reference=with_reference), hide_index=True, width="stretch")


def metric_tiles(metrics: list[dict[str, Any]], names: list[str], columns: int = 4) -> None:
    """Headline tiles; each tile's help text names its source artifact."""
    by_name = {m["name"]: m for m in metrics}
    cols = st.columns(columns)
    for i, name in enumerate(names):
        metric = by_name.get(name)
        with cols[i % columns]:
            if metric is None:
                st.metric(name, NOT_AVAILABLE)
            else:
                st.metric(metric["label"], fmt_metric(metric), help=provenance_text(metric.get("provenance")).replace("`", ""), border=True)
