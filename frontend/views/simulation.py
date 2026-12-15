"""Simulation & Export: Verilog-A source, export/equivalence report, SPICE results (Samur's artifacts)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ..api_client import ApiClient, ApiError, get_client
from ..charts.iv_curves import table_to_columns
from ..charts.spice import csv_curve_figure, spice_bar_figure
from ..components.artifact_viewer import view_artifact
from ..components.error_panel import empty_state, fixture_banner, show_error
from ..components.metric_card import metric_table
from ..components.provenance import provenance_caption
from ..components.run_selector import run_selector
from ..formatting import NOT_AVAILABLE, fmt_number


def render_simulation(client: ApiClient, run_id: str) -> None:
    try:
        sim = client.simulation(run_id)
    except ApiError as exc:
        show_error(exc, context="Simulation data")
        return
    for error in sim["errors"]:
        st.warning(error, icon=":material/warning:")

    st.subheader("Verilog-A export")
    if sim["verilog_a_path"]:
        view_artifact(client, run_id, {"path": sim["verilog_a_path"], "kind": "verilog_a", "media_type": "text/plain"}, key=f"va-{run_id}")
    else:
        empty_state("No Verilog-A file", "No Verilog-A export (export/model.va or model.va) has been generated for this run.")
    if sim["export_available"]:
        metric_table(sim["export"])
        details = sim.get("export_details") or {}
        if details:
            st.json(details, expanded=False)
        provenance_caption(sim.get("export_provenance"))
    else:
        st.caption("Export / equivalence report: not generated yet (export/export_report.json).")

    st.subheader("SPICE benchmark")
    if sim["spice_available"] and sim["spice_rows"]:
        rows = sim["spice_rows"]
        st.dataframe(
            pd.DataFrame([{
                "Circuit": r["circuit"], "Model": r["model"],
                "Convergence": f"{r['convergence_rate'] * 100:.3g} %" if r["convergence_rate"] is not None else NOT_AVAILABLE,
                "Median runtime (s)": fmt_number(r["median_runtime_s"]), "IQR (s)": fmt_number(r["iqr_runtime_s"]),
                "Newton iter.": fmt_number(r["newton_iterations"]), "Repeats": r["n_repeats"] if r["n_repeats"] is not None else NOT_AVAILABLE,
                "Scenarios": r["n_scenarios"] if r["n_scenarios"] is not None else NOT_AVAILABLE,
            } for r in rows]),
            hide_index=True, width="stretch",
        )
        c1, c2 = st.columns(2)
        c1.plotly_chart(spice_bar_figure(rows, "median_runtime_s", title="Median SPICE runtime", y_title="runtime (s)"), width="stretch", key=f"rt-{run_id}")
        c2.plotly_chart(spice_bar_figure(rows, "convergence_rate", title="SPICE convergence rate", y_title="fraction converged"), width="stretch", key=f"cv-{run_id}")
        st.caption("Speed ratios are not computed here; they are reported only as measured in spice_report.json.")
        provenance_caption(sim.get("spice_provenance"))
    else:
        empty_state("SPICE results not generated yet", "spice/spice_report.json is not present for this run.")

    spice_curves = [p for p in sim["curve_artifacts"] if p.startswith("spice/")]
    if spice_curves:
        st.subheader("Simulation waveforms")
        choice = st.selectbox("Curve artifact", spice_curves, key=f"spc-{run_id}")
        try:
            table = client.table(run_id, choice)
            st.plotly_chart(csv_curve_figure(table_to_columns(table), choice), width="stretch", key=f"spfig-{run_id}-{choice}")
            provenance_caption(table["provenance"])
            if table["truncated"]:
                st.caption("Only the first rows are plotted (row limit).")
        except ApiError as exc:
            show_error(exc, context=choice)


def render() -> None:
    client = get_client()
    st.title("Simulation & Export")
    st.caption("Verilog-A model, equivalence report and ngspice results recorded for the selected run.")
    run = run_selector(client, key="cai_sim_run")
    if not run:
        return
    if run.get("is_fixture"):
        fixture_banner()
    render_simulation(client, run["run_id"])
