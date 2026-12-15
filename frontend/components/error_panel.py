"""Uniform error / empty / unavailable states."""

from __future__ import annotations

import streamlit as st

from ..api_client import ApiError

HINTS = {
    "backend_unreachable": "Start the backend: `python scripts/run_local.py` (or `python -m uvicorn backend.app.main:app`).",
    "agent_unavailable": "Browsing completed results still works. Configure AGENT_MODE when Ruslan's agent is reachable.",
    "gateway_unavailable": "Job status needs Ruslan's Job Gateway ledger (jobs.db). Completed results remain available.",
    "run_not_found": "The run id may be mistyped, or the run folder has not been backed up to this machine.",
    "unauthorized": "This deployment requires API_TOKEN in your .env.",
    "agent_timeout": "The agent is still busy or stuck. You can retry; a retry with the same request id never submits twice.",
}


def show_error(error: ApiError | Exception, *, context: str = "") -> None:
    if isinstance(error, ApiError):
        icon = ":material/cloud_off:" if error.code in {"backend_unreachable", "agent_unavailable", "gateway_unavailable"} else ":material/error:"
        st.error(f"{context + ': ' if context else ''}{error.message}", icon=icon)
        hint = HINTS.get(error.code)
        if hint:
            st.caption(hint)
        if error.request_id:
            st.caption(f"Request ID `{error.request_id}`")
    else:
        st.error(f"{context}: unexpected error ({type(error).__name__}).", icon=":material/error:")


def empty_state(title: str, detail: str) -> None:
    with st.container(border=True):
        st.markdown(f"**{title}**")
        st.caption(detail)


def fixture_banner() -> None:
    st.warning("**DEVELOPMENT / TEST FIXTURE** — synthetic values for UI testing. Not a research result.", icon=":material/science:")
