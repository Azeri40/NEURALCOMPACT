"""Job status (Gateway ledger), GPU budget, monitoring and authorised cancellation."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ..api_client import ApiClient, ApiError, get_client
from ..components.error_panel import empty_state, show_error
from ..components.status_card import run_status_badge
from ..formatting import NOT_AVAILABLE, fmt_dt, fmt_duration
from ..settings import get_frontend_settings

TERMINAL_MESSAGES = {
    "failed": "The job failed. Check the log tail and the run's artifacts; partial results are not reported as final.",
    "timeout": "The job reached its --time limit. Resubmitting with the same RUN_ID resumes from checkpoints/last.pt.",
    "out_of_memory": "The job ran out of memory. Reduce batch or model size before resubmitting.",
    "cancelled": "The job was cancelled.",
}


def job_panel(client: ApiClient, job_id: str) -> None:
    """Job detail; polls every POLL_INTERVAL_S seconds while the job is active."""
    interval = get_frontend_settings().poll_interval_s

    def body() -> dict | None:
        try:
            job = client.job(job_id)
        except ApiError as exc:
            show_error(exc, context=f"Job {job_id}")
            return None
        with st.container(border=True):
            top = st.columns([3, 1])
            top[0].markdown(f"**Slurm job `{job['job_id']}`** · {job.get('job_name') or ''} · owner {job.get('owner') or NOT_AVAILABLE}")
            with top[1]:
                run_status_badge(job["state"])
            st.caption(
                f"Submitted {fmt_dt(job.get('submitted_at'))} · started {fmt_dt(job.get('started_at'))} · "
                f"duration {fmt_duration(job.get('duration_s'))} · slice {job.get('gpu_slice') or NOT_AVAILABLE}"
            )
            if job.get("reason"):
                st.info(f"Queue reason **{job['reason']}** — {job.get('reason_explanation') or 'see squeue documentation.'}", icon=":material/schedule:")
            if job["state"] in TERMINAL_MESSAGES:
                (st.error if job["state"] != "cancelled" else st.warning)(TERMINAL_MESSAGES[job["state"]])
            progress = job.get("progress") or {}
            if progress.get("fraction") is not None:
                st.progress(progress["fraction"], text=f"Epoch {progress['current_epoch']} / {progress['total_epochs']}")
            elif job["is_active"]:
                st.caption("Training progress unknown (epoch count not recorded yet).")
            if job.get("requested_resources"):
                st.caption("Requested: " + ", ".join(f"{k}={v}" for k, v in job["requested_resources"].items()))
            if job.get("log_tail"):
                with st.expander("Recent log lines (redacted)"):
                    st.code("\n".join(job["log_tail"]))
        return job

    if st.button("Refresh now", key=f"refresh-{job_id}", icon=":material/refresh:", type="tertiary"):
        st.rerun(scope="app")
    first = None
    try:
        first = client.job(job_id)
    except ApiError:
        pass
    active = bool(first and first["is_active"])

    @st.fragment(run_every=interval if active else None)
    def live() -> None:
        body()

    live()


def cancel_form(client: ApiClient, run_id: str, job_id: str) -> None:
    with st.expander("Cancel this job", icon=":material/stop_circle:"):
        st.caption("Cancellation goes through the approved Job Gateway, only for your own CompactAI job. It never runs scancel directly.")
        with st.form(f"cancel-{job_id}"):
            reason = st.text_input("Reason", max_chars=200)
            sure = st.checkbox(f"I want to cancel job {job_id} of run {run_id}")
            if st.form_submit_button("Cancel job", type="primary"):
                if not sure:
                    st.warning("Tick the confirmation box first.")
                else:
                    try:
                        result = client.cancel(run_id, reason, job_id)
                        st.success(result["message"])
                    except ApiError as exc:
                        show_error(exc, context="Cancellation refused")


def render() -> None:
    client = get_client()
    st.title("Training Jobs")
    st.caption("CompactAI jobs recorded by Ruslan's Job Gateway (jobs.db, read-only). GPU work runs only through Slurm.")
    try:
        budget = client.budget()
    except ApiError as exc:
        budget = None
        show_error(exc, context="GPU budget")
    if budget:
        if budget["available"]:
            cols = st.columns(3)
            cols[0].metric("Remaining fast-slice budget", f"{budget['remaining_minutes'] / 60:.1f} h", border=True)
            cols[1].metric("Open jobs", f"{budget['open_jobs']} / {budget['max_open_jobs']}" if budget.get("open_jobs") is not None else NOT_AVAILABLE, border=True)
            cols[2].metric("Source", budget.get("source") or NOT_AVAILABLE, border=True)
            if budget["remaining_minutes"] <= 0:
                st.error("GPU budget exhausted — new training jobs will be refused by the Gateway.", icon=":material/money_off:")
        else:
            st.info(budget.get("message") or "GPU budget not available.", icon=":material/info:")

    state = st.selectbox("State", ["", "running", "queued", "pending", "completed", "failed", "cancelled", "timeout", "out_of_memory"], format_func=lambda v: v or "All")
    try:
        jobs = client.jobs(state=state, limit=100)["items"]
    except ApiError as exc:
        show_error(exc, context="Job list")
        return
    if not jobs:
        empty_state("No jobs", "No CompactAI job matches this filter.")
        return
    st.dataframe(
        pd.DataFrame([{
            "Job": j["job_id"], "Run": j.get("run_id") or "—", "Name": j.get("job_name"), "Owner": j.get("owner"), "State": j["state"],
            "Reason": j.get("reason") or "", "Slice": j.get("gpu_slice"), "Submitted": fmt_dt(j.get("submitted_at")), "Duration": fmt_duration(j.get("duration_s")),
        } for j in jobs]),
        hide_index=True, width="stretch",
    )
    job_id = st.selectbox("Job detail", [j["job_id"] for j in jobs], format_func=lambda jid: f"{jid} · {next(j['state'] for j in jobs if j['job_id'] == jid)}")
    job_panel(client, job_id)
    job = next(j for j in jobs if j["job_id"] == job_id)
    if job["is_active"] and job.get("run_id"):
        cancel_form(client, job["run_id"], job_id)
