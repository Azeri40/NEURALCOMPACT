"""Model comparison across 2–8 real runs. No ranking; fairness warnings first."""

from __future__ import annotations

import hashlib

import pandas as pd
import streamlit as st

from ..api_client import ApiError, get_client
from ..charts.comparison import metric_bar_figure
from ..components.error_panel import empty_state, show_error
from ..formatting import fmt_metric

GROUP_TITLES = {"accuracy": "Accuracy", "figures_of_merit": "Figures of merit", "performance": "Training & inference cost",
                "physics": "Physics violations", "spice": "SPICE"}


def render() -> None:
    client = get_client()
    st.title("Model Comparison")
    st.caption("Classical baselines, unconstrained MLP, soft-PINN, hard-PCNN and other variants — side by side, from recorded artifacts only.")
    try:
        runs = client.runs(limit=200)["items"]
    except ApiError as exc:
        show_error(exc, context="Runs")
        return
    if len(runs) < 2:
        empty_state("Not enough runs", "At least two recorded runs are needed for a comparison.")
        return
    label_of = {r["run_id"]: f"{r.get('model') or '?'} · {r['run_id'][-7:]}" + (" (fixture)" if r.get("is_fixture") else "") for r in runs}
    selected = st.multiselect("Runs to compare (2–8)", [r["run_id"] for r in runs], max_selections=8,
                              default=[r["run_id"] for r in runs if r["status"] == "completed"][:2],
                              format_func=lambda rid: f"{label_of[rid]} — {rid}")
    if len(selected) < 2:
        st.info("Select at least two runs.")
        return
    try:
        result = client.compare(selected)
    except ApiError as exc:
        show_error(exc, context="Comparison")
        return
    if not result["comparable"]:
        st.error("These runs are **not directly comparable** — the comparison may not be scientifically fair.", icon=":material/balance:")
    for warning in result["warnings"]:
        st.warning(warning, icon=":material/warning:")
    st.caption("Runs are listed in your selection order; the platform does not rank models.")

    labels = {rid: label_of[rid] for rid in selected}
    selection_key = hashlib.sha256("|".join(selected).encode()).hexdigest()[:10]  # options depend on the selection
    for group, title in GROUP_TITLES.items():
        rows = [r for r in result["rows"] if r["group"] == group]
        if not rows:
            continue
        st.subheader(title)
        table = pd.DataFrame(
            [{"Metric": r["label"], "Unit": r.get("unit") or "", **{labels[rid]: fmt_metric(r["values"][rid]) for rid in selected}} for r in rows]
        )
        st.dataframe(table, hide_index=True, width="stretch")
        charted = [r for r in rows if sum(r["values"][rid]["value"] is not None for rid in selected) >= 2]
        if charted:
            by_label = {r["label"]: r for r in charted}
            pick = st.selectbox(f"Chart a {title.lower()} metric", list(by_label), key=f"cmp-{group}-{selection_key}")
            row = by_label[pick]
            log = st.toggle("Log axis", key=f"cmplog-{group}-{selection_key}", value=row.get("unit") == "A")
            st.plotly_chart(metric_bar_figure(row, selected, labels, log_y=log), width="stretch", key=f"cmpfig-{group}-{pick}-{log}")
    with st.expander("Datasets and protocols", icon=":material/dataset:"):
        st.dataframe(pd.DataFrame([{"Run": r["run_id"], "Template": r.get("template"), "Model": r.get("model"), "Dataset hash": r.get("dataset_hash"),
                                    "Status": r["status"]} for r in result["runs"]]), hide_index=True, width="stretch")
