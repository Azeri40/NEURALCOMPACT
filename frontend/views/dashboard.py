"""Experiment Results Dashboard: everything recorded for one run, with provenance."""

from __future__ import annotations

import streamlit as st

from ..api_client import ApiClient, ApiError, get_client
from ..charts.iv_curves import (
    has_iv_columns,
    iv_figure,
    parity_figure,
    residual_figure,
    table_to_columns,
)
from ..charts.loss import loss_figure
from ..components.artifact_viewer import artifact_viewer
from ..components.error_panel import empty_state, fixture_banner, show_error
from ..components.metric_card import metric_table, metric_tiles
from ..components.provenance import provenance_caption
from ..components.run_selector import run_selector
from ..components.status_card import run_status_badge
from ..formatting import NOT_AVAILABLE, fmt_dt, fmt_duration
from ..settings import get_frontend_settings
from .jobs import cancel_form, job_panel
from .physics import render_fom, render_physics
from .simulation import render_simulation

ACTIVE = {"pending", "queued", "running"}


def render_overview(run: dict) -> None:
    c = st.columns(4)
    c[0].metric("Template", run.get("template") or NOT_AVAILABLE, border=True)
    c[1].metric("Model", run.get("model") or NOT_AVAILABLE, border=True)
    c[2].metric("Seed", run["seed"] if run.get("seed") is not None else NOT_AVAILABLE, border=True)
    c[3].metric("Training duration", fmt_duration(run.get("duration_s")), border=True)
    with st.container(border=True):
        st.markdown(
            f"**Dataset hash** `{run.get('dataset_hash') or NOT_AVAILABLE}`  \n"
            f"**Git commit** `{run.get('git_sha') or NOT_AVAILABLE}`  \n"
            f"**Slurm job** `{run.get('slurm_job_id') or NOT_AVAILABLE}` · **owner** {run.get('owner') or NOT_AVAILABLE}  \n"
            f"**Started** {fmt_dt(run.get('started_at'))} · **Ended** {fmt_dt(run.get('ended_at'))}  \n"
            f"**Status source** {run.get('status_source')}"
        )
    if run.get("meta_error"):
        st.warning(f"meta.json: {run['meta_error']}")
    st.markdown(f"**Experiment configuration** (`{run.get('config_source') or 'config.yaml'}`)")
    if run.get("config"):
        st.json(run["config"], expanded=False)
    else:
        st.caption(run.get("config_error") or "config.yaml not available.")


def render_training(client: ApiClient, run: dict) -> None:
    run_id = run["run_id"]
    interval = get_frontend_settings().poll_interval_s
    active = run["status"] in ACTIVE

    @st.fragment(run_every=interval if active else None)
    def live() -> None:
        try:
            loss = client.loss(run_id)
        except ApiError as exc:
            show_error(exc, context="Training metrics")
            return
        c = st.columns(3)
        c[0].metric("Current epoch", loss["current_epoch"] if loss["current_epoch"] is not None else NOT_AVAILABLE, border=True)
        c[1].metric("Total epochs", loss["total_epochs"] if loss["total_epochs"] is not None else NOT_AVAILABLE, border=True)
        last = loss["points"][-1] if loss["points"] else {}
        c[2].metric("Last validation loss", f"{last['val_loss']:.4e}" if last.get("val_loss") is not None else NOT_AVAILABLE, border=True)
        if loss["progress"] is not None:
            st.progress(loss["progress"], text=f"Training progress {loss['progress'] * 100:.1f} % (epoch {loss['current_epoch']}/{loss['total_epochs']})")
        elif active:
            st.caption("Progress unknown: total epochs or current epoch not recorded.")
        log_y = st.toggle("Log-scale loss axis", value=True, key=f"losslog-{run_id}")
        st.plotly_chart(loss_figure(loss["points"], log_y=log_y, run_id=run_id), width="stretch", key=f"loss-{run_id}")
        if loss["skipped_lines"]:
            st.caption(f"{loss['skipped_lines']} incomplete/corrupt line(s) in metrics.jsonl skipped (e.g. a line still being written).")
        if loss["truncated"]:
            st.caption("Long log: points were thinned/tail-read for display.")
        provenance_caption(loss.get("provenance"))
        if active:
            st.caption(f":material/sync: Auto-refresh every {interval:.0f} s while the run is active.")

    live()
    try:
        jobs = client.jobs(run_id=run_id, limit=5)["items"]
    except ApiError as exc:
        show_error(exc, context="Job status")
        jobs = []
    if jobs:
        job_panel(client, jobs[0]["job_id"])
        if jobs[0]["is_active"]:
            cancel_form(client, run_id, jobs[0]["job_id"])
    elif active:
        st.caption("No job is recorded for this run in the Gateway ledger.")


def render_accuracy(client: ApiClient, run: dict) -> None:
    run_id = run["run_id"]
    try:
        bench = client.benchmark(run_id)
    except ApiError as exc:
        show_error(exc, context="Benchmark")
        return
    if bench["available"]:
        metric_tiles(bench["accuracy"], ["mae", "rmse", "nrmse", "log_rmse"])
        metric_table(bench["accuracy"] + bench["performance"])
        st.caption("Fractions are displayed as percent (×100). Missing metrics stay 'Not available'.")
        provenance_caption(bench.get("provenance"))
    else:
        empty_state("Benchmark not generated yet", bench.get("error") or "No benchmark report (benchmark.json, or metrics in run.json) for this run.")

    st.subheader("I–V characteristics")
    try:
        manifest = client.artifacts(run_id)
    except ApiError as exc:
        show_error(exc, context="Artifacts")
        return
    paths = {a["path"] for a in manifest["artifacts"]}
    scale = st.segmented_control("Current axis", ["Log |Id|", "Linear Id"], default="Log |Id|", key=f"ivscale-{run_id}") or "Log |Id|"
    log_y = scale.startswith("Log")
    st.caption("Log scale reveals subthreshold error across 8+ decades that a linear axis hides; it shows |Id| (sign preserved on the linear axis).")
    shown = False
    for sweep, csv_path, png_path in (("transfer", "curves/iv_transfer.csv", "figures/iv_transfer.png"), ("output", "curves/iv_output.csv", "figures/iv_output.png")):
        if csv_path in paths:
            try:
                table = client.table(run_id, csv_path)
            except ApiError as exc:
                show_error(exc, context=csv_path)
                continue
            columns = table_to_columns(table)
            st.plotly_chart(iv_figure(columns, sweep=sweep, log_y=log_y, run_id=run_id), width="stretch", key=f"iv-{sweep}-{run_id}-{log_y}")
            if has_iv_columns(columns):
                with st.expander(f"{sweep.capitalize()} residuals and parity", icon=":material/scatter_plot:"):
                    st.plotly_chart(residual_figure(columns, sweep=sweep), width="stretch", key=f"res-{sweep}-{run_id}")
                    st.plotly_chart(parity_figure(columns), width="stretch", key=f"par-{sweep}-{run_id}")
                with st.expander("Data table", icon=":material/table:"):
                    st.dataframe(table["rows"][:2000], width="stretch")
            provenance_caption(table["provenance"])
            shown = True
        elif png_path in paths:
            st.image(client.artifact_bytes(run_id, png_path), caption=f"{run_id}/{png_path} (original artifact image; numeric curve data not provided)")
            shown = True
    if not shown:
        empty_state("I–V curves not generated yet", "Expected curves/iv_transfer.csv (vgs, vds, i_ref, i_pred) or figures/iv_transfer.png.")


def render() -> None:
    client = get_client()
    st.title("Experiment Results Dashboard")
    st.caption("Every value on this page is read from the selected run's artifacts and labelled with its source.")
    selected = run_selector(client, key="cai_dash_run")
    if not selected:
        return
    try:
        run = client.run(selected["run_id"])
    except ApiError as exc:
        show_error(exc, context="Run detail")
        return
    head = st.columns([4, 1])
    head[0].markdown(f"### `{run['run_id']}`")
    with head[1]:
        run_status_badge(run["status"])
    if run.get("is_fixture"):
        fixture_banner()
    if run["status"] in {"failed", "timeout", "out_of_memory", "cancelled"}:
        st.error(f"This run ended with status **{run['status']}**. Results below may be partial or missing.", icon=":material/error:")

    tabs = st.tabs(["Overview", "Training", "Accuracy & I–V", "Physics", "Figures of merit", "Simulation & export", "Artifacts"])
    with tabs[0]:
        render_overview(run)
    with tabs[1]:
        render_training(client, run)
    with tabs[2]:
        render_accuracy(client, run)
    with tabs[3]:
        render_physics(client, run["run_id"])
    with tabs[4]:
        render_fom(client, run["run_id"])
    with tabs[5]:
        render_simulation(client, run["run_id"])
    with tabs[6]:
        artifact_viewer(client, run["run_id"], key=f"art-{run['run_id']}")
