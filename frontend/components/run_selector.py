"""Run picker shared by the dashboard, physics, simulation and replay pages."""

from __future__ import annotations

import streamlit as st

from ..api_client import ApiClient, ApiError
from ..session import select_run, selected_run
from .error_panel import empty_state, show_error


def run_selector(client: ApiClient, *, key: str, status: str | None = None, label: str = "Experiment run") -> dict | None:
    """Select box of runs; honours ``?run=<id>`` and the session's selected run."""
    try:
        runs = client.runs(limit=200, status=status)["items"]
    except ApiError as exc:
        show_error(exc, context="Could not list runs")
        return None
    if not runs:
        empty_state("No runs found", "No experiment runs are recorded yet" + (f" with status '{status}'." if status else "."))
        return None
    ids = [r["run_id"] for r in runs]
    wanted = st.query_params.get("run") or selected_run()
    index = ids.index(wanted) if wanted in ids else 0
    by_id = {r["run_id"]: r for r in runs}

    def label_of(run_id: str) -> str:
        r = by_id[run_id]
        fixture = " · FIXTURE" if r.get("is_fixture") else ""
        return f"{run_id}  [{r['status']}]{fixture}"

    choice = st.selectbox(label, ids, index=index, key=key, format_func=label_of)
    if choice != selected_run():
        select_run(choice)
    if st.query_params.get("run") != choice:
        st.query_params["run"] = choice
    return by_id[choice]
