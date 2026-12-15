"""Replay Mode: step through a completed run's recorded events (no LLM, no GPU)."""

from __future__ import annotations

import json

import streamlit as st

from ..api_client import ApiError, get_client
from ..charts.loss import loss_figure
from ..components.error_panel import empty_state, fixture_banner, show_error
from ..components.run_selector import run_selector
from ..formatting import fmt_dt
from .physics import render_fom, render_physics

KIND_ICON = {"config": ":material/settings:", "agent_tool": ":material/build:", "agent_answer": ":material/forum:", "training": ":material/trending_down:",
             "physics": ":material/rule:", "benchmark": ":material/analytics:", "export": ":material/memory:", "spice": ":material/electric_bolt:",
             "note": ":material/flag:"}


def render() -> None:
    client = get_client()
    st.title("Replay")
    replay_param = st.query_params.get("replay")
    if replay_param:
        st.query_params["run"] = replay_param
    run = run_selector(client, key="cai_replay_run", status="completed", label="Completed run to replay")
    if not run:
        return
    run_id = run["run_id"]
    if st.query_params.get("replay") != run_id:
        st.query_params["replay"] = run_id
    try:
        replay = client.replay(run_id)
    except ApiError as exc:
        show_error(exc, context="Replay")
        return

    st.error(
        f"**{replay['label']}**  \nRun `{run_id}` · originally executed {fmt_dt(replay.get('original_started_at'))}"
        f" → {fmt_dt(replay.get('original_ended_at'))}. Nothing is being trained or generated now.",
        icon=":material/replay:",
    )
    if run.get("is_fixture"):
        fixture_banner()
    for notice in replay["notices"]:
        st.info(notice, icon=":material/info:")
    events = replay["events"]
    if not events:
        empty_state("Nothing recorded", "This run has no replayable artifacts.")
        return

    step_key = f"cai_replay_step_{run_id}"
    step = st.session_state.setdefault(step_key, 0)
    nav = st.columns([1, 1, 1, 3])
    if nav[0].button("Previous", disabled=step == 0, icon=":material/skip_previous:"):
        st.session_state[step_key] = step - 1
        st.rerun()
    if nav[1].button("Next", disabled=step >= len(events) - 1, icon=":material/skip_next:"):
        st.session_state[step_key] = step + 1
        st.rerun()
    if nav[2].button("Show all", icon=":material/fast_forward:"):
        st.session_state[step_key] = len(events) - 1
        st.rerun()
    nav[3].progress((step + 1) / len(events), text=f"Recorded event {step + 1} of {len(events)}")

    for event in events[: step + 1]:
        with st.container(border=True):
            st.markdown(f"{KIND_ICON.get(event['kind'], '')} **{event['title']}**")
            stamp = fmt_dt(event.get("timestamp")) if event.get("timestamp") else "time not recorded"
            st.caption(f"{stamp} · source `{event.get('source_artifact') or '—'}`")
            if event["kind"] in {"config", "agent_tool", "agent_answer"}:
                st.code(json.dumps(event["payload"], indent=2, default=str)[:4000], language="json")
            elif event["kind"] == "training":
                p = event["payload"]
                st.write(f"epoch {p['epoch']} · train loss {p.get('train_loss')} · val loss {p.get('val_loss')}")

    if step >= len(events) - 1:
        st.subheader("Original recorded results")
        try:
            loss = client.loss(run_id)
            st.plotly_chart(loss_figure(loss["points"], run_id=run_id), width="stretch", key=f"rp-loss-{run_id}")
        except ApiError as exc:
            show_error(exc, context="Loss")
        render_physics(client, run_id)
        render_fom(client, run_id)
