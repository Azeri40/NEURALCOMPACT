"""Service status and run status badges."""

from __future__ import annotations

import streamlit as st

from ..formatting import STATUS_COLOR, STATUS_ICON

COMPONENT_LABELS = {
    "runs_storage": "Results storage",
    "device_templates": "Device templates",
    "agent": "LLM agent",
    "job_ledger": "Job ledger (jobs.db)",
    "job_gateway": "Job Gateway",
}
STATE_BADGE = {"ok": ("Connected", "green", ":material/check_circle:"), "disabled": ("Not connected", "gray", ":material/link_off:"),
               "unavailable": ("Unavailable", "orange", ":material/cloud_off:"), "error": ("Error", "red", ":material/error:")}


def run_status_badge(status: str) -> None:
    st.badge(status.replace("_", " ").upper(), icon=STATUS_ICON.get(status), color=STATUS_COLOR.get(status, "gray"))


def component_status(ready: dict) -> None:
    components = ready.get("components", {})
    cols = st.columns(len(COMPONENT_LABELS))
    for col, (key, label) in zip(cols, COMPONENT_LABELS.items(), strict=False):
        item = components.get(key, {"status": "error", "detail": "Not reported"})
        text, color, icon = STATE_BADGE.get(item["status"], STATE_BADGE["error"])
        with col, st.container(border=True):
            st.caption(label)
            st.badge(text, color=color, icon=icon)
            if item.get("detail"):
                st.caption(item["detail"])
