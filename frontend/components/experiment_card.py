"""Compact run summary card and deterministic result card (from API data only)."""

from __future__ import annotations

import streamlit as st

from ..formatting import CHECK_BADGE, fmt_dt, fmt_duration
from .metric_card import metric_table
from .status_card import run_status_badge


def experiment_card(run: dict) -> None:
    with st.container(border=True):
        top = st.columns([3, 1])
        top[0].markdown(f"**`{run['run_id']}`**")
        with top[1]:
            run_status_badge(run["status"])
        st.caption(
            f"Template **{run.get('template') or '—'}** · model **{run.get('model') or '—'}** · "
            f"started {fmt_dt(run.get('started_at') or run.get('created_at'))} · duration {fmt_duration(run.get('duration_s'))}"
            + (" · **FIXTURE**" if run.get("is_fixture") else "")
        )


def result_card(card: dict) -> None:
    """Deterministic card rendered from artifacts (never from LLM text)."""
    with st.container(border=True):
        cols = st.columns([3, 1, 1])
        cols[0].markdown(f"**Result card** · `{card['run_id']}` · {card['title']}")
        with cols[1]:
            run_status_badge(card["status"])
        text, color = CHECK_BADGE[card["physics_overall"]]
        cols[2].badge(f"Physics {text}", color=color)
        if card.get("is_fixture"):
            st.caption(":material/science: DEVELOPMENT / TEST FIXTURE — not a research result.")
        metric_table(card["metrics"])
