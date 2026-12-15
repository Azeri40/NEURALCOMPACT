"""Sidebar: brand, backend status and quick context."""

from __future__ import annotations

import streamlit as st

from ..api_client import ApiError, get_client
from ..settings import ASSETS


@st.cache_data(ttl=10, show_spinner=False)
def _health(_base: str) -> dict | None:
    try:
        return get_client().health()
    except ApiError:
        return None


def sidebar() -> None:
    st.logo(str(ASSETS / "compactai_mark.svg"), size="large")
    with st.sidebar:
        client = get_client()
        health = _health(client.settings.api_base_url)
        if health is None:
            st.badge("Backend offline", icon=":material/cloud_off:", color="red")
        else:
            st.badge(f"Backend {health['version']} · {health['mode']}", icon=":material/dns:", color="green")
            if health["mode"] == "development":
                st.caption(":material/science: Development mode — fixture data may be shown and is labelled.")
        st.caption("CompactAI · Team 17 · AI Academy")
