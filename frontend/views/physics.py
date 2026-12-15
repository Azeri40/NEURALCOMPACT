"""Physics validation panel (Tural's physics_report.json) and figures of merit."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ..api_client import ApiClient, ApiError, get_client
from ..charts.iv_curves import table_to_columns
from ..charts.physics import gummel_figure, physics_margin_figure
from ..components.error_panel import empty_state, fixture_banner, show_error
from ..components.metric_card import metric_table
from ..components.provenance import provenance_caption, provenance_text
from ..components.run_selector import run_selector
from ..formatting import CHECK_BADGE, NOT_AVAILABLE, fmt_number


def render_physics(client: ApiClient, run_id: str) -> None:
    try:
        physics = client.physics(run_id)
    except ApiError as exc:
        show_error(exc, context="Physics report")
        return
    if not physics["available"]:
        empty_state("Physics validation not generated yet", physics.get("error") or "physics_report.json is not present for this run.")
        return
    text, color = CHECK_BADGE[physics["overall_status"]]
    st.badge(f"Overall physics: {text}", color=color, icon=":material/verified:" if text == "PASS" else ":material/rule:")
    frame = pd.DataFrame(
        [{
            "Constraint": c["label"], "Status": CHECK_BADGE[c["status"]][0],
            "Measured": fmt_number(c["value"]) + (f" {c['unit']}" if c.get("unit") and c["value"] is not None else ""),
            "Tolerance": fmt_number(c["tolerance"]) if c["tolerance"] is not None else NOT_AVAILABLE,
            "Explanation": c.get("explanation") or "", "Source": provenance_text(c.get("provenance")).replace("`", ""),
        } for c in physics["checks"]]
    )
    st.dataframe(frame, hide_index=True, width="stretch")
    st.caption("Tolerances and pass/fail decisions are taken from the report as written by the physics engine; the UI does not redefine them.")
    st.plotly_chart(physics_margin_figure(physics["checks"]), width="stretch", key=f"phys-{run_id}")
    provenance_caption(physics.get("provenance"))
    try:
        manifest = client.artifacts(run_id)
        gst = next((a["path"] for a in manifest["artifacts"] if a["path"].endswith("gst.csv")), None)
        gst_png = next((a["path"] for a in manifest["artifacts"] if a["path"].endswith("gst.png")), None)
        if gst:
            st.plotly_chart(gummel_figure(table_to_columns(client.table(run_id, gst))), width="stretch", key=f"gst-{run_id}")
        elif gst_png:
            st.image(client.artifact_bytes(run_id, gst_png), caption=f"{run_id}/{gst_png} (original artifact image)")
        else:
            st.caption("Gummel symmetry curve: not generated yet (expects curves/gst.csv or figures/gst.png).")
    except ApiError as exc:
        show_error(exc, context="GST data")


def render_fom(client: ApiClient, run_id: str) -> None:
    try:
        bench = client.benchmark(run_id)
    except ApiError as exc:
        show_error(exc, context="Benchmark")
        return
    if not bench["available"]:
        empty_state("Figures of merit not generated yet", bench.get("error") or "No benchmark report (benchmark.json, or metrics in run.json) for this run.")
        return
    st.caption(
        f"Reference model: **{bench.get('reference_model') or NOT_AVAILABLE}** · dataset hash `{bench.get('dataset_hash') or NOT_AVAILABLE}` · "
        f"protocol `{bench.get('eval_protocol') or NOT_AVAILABLE}`. Relative error is shown only where it is meaningful (Ion, Ioff, Ion/Ioff, SS)."
    )
    metric_table(bench["figures_of_merit"], with_reference=True)
    provenance_caption(bench.get("provenance"))


def render() -> None:
    client = get_client()
    st.title("Physics Validation & Figures of Merit")
    st.caption("Zero current, Gummel symmetry, smoothness, monotonicity, passivity and charge conservation, from the run's physics report.")
    run = run_selector(client, key="cai_phys_run")
    if not run:
        return
    if run.get("is_fixture"):
        fixture_banner()
    tab_physics, tab_fom = st.tabs(["Physics checks", "Figures of merit"])
    with tab_physics:
        render_physics(client, run["run_id"])
    with tab_fom:
        render_fom(client, run["run_id"])
