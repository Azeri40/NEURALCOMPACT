"""Settings & System Health. Shows safe configuration only — never tokens or full secret URLs."""

from __future__ import annotations

from urllib.parse import urlparse

import streamlit as st

from ..api_client import ApiError, get_client
from ..components.error_panel import show_error
from ..components.status_card import component_status
from ..settings import get_frontend_settings


def _safe_url(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.hostname}:{parsed.port}" if parsed.port else f"{parsed.scheme}://{parsed.hostname}"


def render() -> None:
    client = get_client()
    settings = get_frontend_settings()
    st.title("Settings & System Health")
    try:
        ready = client.ready()
        caps = client.capabilities()
    except ApiError as exc:
        show_error(exc, context="Backend")
        return
    component_status(ready)
    cols = st.columns(3)
    cols[0].metric("Application version", ready["version"], border=True)
    cols[1].metric("Runtime mode", ready["mode"], border=True)
    cols[2].metric("Agent mode", caps["agent_mode"], border=True)
    st.markdown(
        f"- Backend: `{_safe_url(settings.api_base_url)}` · authentication {'required' if caps['auth_required'] else 'not required (local only)'}\n"
        f"- Job Gateway connected: **{caps['gateway_available']}** · cancellation {'enabled' if caps['cancellation_supported'] else 'disabled'}\n"
        f"- Shared ExperimentConfig schema: **{caps['shared_experiment_config']}** · shared evaluation schemas: **{caps['shared_evaluation_schemas']}**\n"
        f"- Job status polling interval: **{settings.poll_interval_s:.0f} s**\n"
        f"- API token configured in this UI: **{settings.api_token is not None}** (value never displayed)"
    )
    st.subheader("Off-server backup")
    st.caption("The GPU server storage is not backed up. Run `python scripts/pull_backup.py` daily on a laptop; "
               "verify with `python scripts/verify_backup.py`. Status is recorded in backup_log.csv at the backup destination.")
