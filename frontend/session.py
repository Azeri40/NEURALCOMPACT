"""Session-state helpers (selected run, chat history). Keys are namespaced ``cai_``."""

from __future__ import annotations

import uuid

import streamlit as st

SELECTED_RUN = "cai_selected_run"
CHAT_HISTORY = "cai_chat_history"
SESSION_ID = "cai_session_id"
COMPARE_RUNS = "cai_compare_runs"


def selected_run() -> str | None:
    return st.session_state.get(SELECTED_RUN)


def select_run(run_id: str | None) -> None:
    st.session_state[SELECTED_RUN] = run_id


def session_id() -> str:
    if SESSION_ID not in st.session_state:
        st.session_state[SESSION_ID] = f"ui-{uuid.uuid4().hex[:16]}"
    return st.session_state[SESSION_ID]


def chat_history() -> list[dict]:
    return st.session_state.setdefault(CHAT_HISTORY, [])
