"""Provenance display: every number is traceable to run_id + artifact (+ SHA-256)."""

from __future__ import annotations

from typing import Any

import streamlit as st


def provenance_text(prov: dict[str, Any] | None) -> str:
    if not prov:
        return "No source artifact"
    sha = (prov.get("sha256") or "")[:12]
    key = f" · `{prov['key']}`" if prov.get("key") else ""
    fixture = " · FIXTURE" if prov.get("fixture") else ""
    return f"`{prov['run_id']}` / `{prov['artifact']}`{key}" + (f" · sha256 `{sha}…`" if sha else "") + fixture


def provenance_caption(prov: dict[str, Any] | None, prefix: str = "Source") -> None:
    st.caption(f"{prefix}: {provenance_text(prov)}")


def run_link(run_id: str, key: str = "") -> None:
    """Button that opens the run in the Results Dashboard."""
    from ..session import select_run

    if st.button(f"Open {run_id}", key=f"open-{run_id}-{key}", icon=":material/open_in_new:", type="tertiary"):
        select_run(run_id)
        st.query_params["run"] = run_id
        pages = st.session_state.get("cai_pages")
        if pages:
            st.switch_page(pages["dashboard"])
