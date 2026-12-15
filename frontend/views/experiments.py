"""Experiment Explorer: search, filter, sort, paginate, open a run."""

from __future__ import annotations

from datetime import UTC, datetime, time

import pandas as pd
import streamlit as st

from ..api_client import ApiError, get_client
from ..components.error_panel import empty_state, show_error
from ..formatting import fmt_dt, fmt_duration
from ..session import select_run

STATUSES = ["", "completed", "running", "queued", "pending", "failed", "cancelled", "timeout", "out_of_memory", "unknown"]
PAGE_SIZE = 25


def render() -> None:
    client = get_client()
    st.title("Experiment Explorer")
    st.caption("Every run recorded under runs/<run_id>/. Values come from the run's own artifacts.")

    try:
        templates = [""] + sorted({t["template_id"] for t in client.templates()})
    except ApiError:
        templates = [""]
    with st.container(border=True):
        c = st.columns([2, 1, 1, 1])
        query = c[0].text_input("Search run id", max_chars=100, placeholder="e.g. pcnn")
        template = c[1].selectbox("Template", templates, format_func=lambda v: v or "All")
        model = c[2].selectbox("Model", ["", "poly_ridge", "lgbm", "mlp", "pinn_soft", "pcnn_hard", "pcnn_sobolev"], format_func=lambda v: v or "All")
        status = c[3].selectbox("Status", STATUSES, format_func=lambda v: v or "All")
        d = st.columns([2, 1, 1])
        dates = d[0].date_input("Started between", value=(), format="YYYY-MM-DD")
        sort = d[1].selectbox("Sort by", ["created_at", "run_id", "template", "model", "status", "duration_s"])
        order = d[2].segmented_control("Order", ["desc", "asc"], default="desc") or "desc"

    since = until = None
    if isinstance(dates, tuple) and len(dates) == 2:
        since = datetime.combine(dates[0], time.min, tzinfo=UTC).isoformat()
        until = datetime.combine(dates[1], time.max, tzinfo=UTC).isoformat()
    page = st.session_state.setdefault("cai_exp_page", 0)
    try:
        result = client.runs(q=query, template=template, model=model, status=status, since=since, until=until,
                             sort=sort, order=order, limit=PAGE_SIZE, offset=page * PAGE_SIZE)
    except ApiError as exc:
        show_error(exc, context="Could not list runs")
        return
    runs = result["items"]
    if not runs:
        if page:
            st.session_state["cai_exp_page"] = 0
            st.rerun()
        empty_state("No matching runs", "Change the filters, or wait for the first completed experiment.")
        return

    frame = pd.DataFrame(
        [{
            "Run ID": r["run_id"], "Template": r.get("template"), "Model": r.get("model"), "Status": r["status"],
            "Started": fmt_dt(r.get("started_at") or r.get("created_at")), "Duration": fmt_duration(r.get("duration_s")),
            "Benchmark": r["availability"].get("benchmark", False), "Physics": r["availability"].get("physics_report", False),
            "Verilog-A": r["availability"].get("verilog_a", False), "SPICE": r["availability"].get("spice_report", False),
            "Fixture": r.get("is_fixture", False),
        } for r in runs]
    )
    event = st.dataframe(frame, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="cai_exp_table")
    pages = -(-result["total"] // PAGE_SIZE)
    nav = st.columns([1, 2, 1])
    if nav[0].button("Previous", disabled=page == 0, icon=":material/chevron_left:"):
        st.session_state["cai_exp_page"] = page - 1
        st.rerun()
    nav[1].caption(f"Page {page + 1} of {pages} · {result['total']} run(s)")
    if nav[2].button("Next", disabled=page + 1 >= pages, icon=":material/chevron_right:"):
        st.session_state["cai_exp_page"] = page + 1
        st.rerun()

    rows = event.selection.rows if event and event.selection else []
    if rows:
        run_id = runs[rows[0]]["run_id"]
        select_run(run_id)
        st.success(f"Selected `{run_id}`")
        pages_map = st.session_state.get("cai_pages", {})
        cols = st.columns(3)
        for col, key, label in zip(cols, ("dashboard", "physics", "replay"), ("Open dashboard", "Physics validation", "Replay"), strict=False):
            if key in pages_map and col.button(label, key=f"go-{key}"):
                st.query_params["run"] = run_id
                st.switch_page(pages_map[key])
