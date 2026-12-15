"""Device Template Library (Tural's device_templates/*/template.yaml)."""

from __future__ import annotations

import streamlit as st

from ..api_client import ApiError, get_client
from ..components.error_panel import empty_state, show_error

STATUS_BADGE = {"available": ("Available", "green"), "incomplete": ("Not complete", "orange"), "invalid": ("Invalid definition", "red")}


def render() -> None:
    client = get_client()
    st.title("Device Template Library")
    st.caption("Open, editable templates: data source, physics constraints, supported models and sweeps. Read from device_templates/.")
    try:
        templates = client.templates()
    except ApiError as exc:
        show_error(exc, context="Templates")
        return
    if not templates:
        empty_state("No templates found", "device_templates/<id>/template.yaml has not been created yet (owner: Tural).")
        return
    for summary in templates:
        text, color = STATUS_BADGE[summary["status"]]
        with st.container(border=True):
            head = st.columns([4, 1])
            head[0].markdown(f"### {summary.get('name') or summary['template_id']}  \n`{summary['template_id']}` · {summary.get('device') or 'device not specified'}")
            head[1].badge(text, color=color)
            if summary.get("error"):
                st.error(summary["error"])
                continue
            if summary["status"] != "available":
                st.caption("This template is not marked as available; its UI presence does not mean the implementation is complete.")
            st.write(summary.get("description") or "No description.")
            cols = st.columns(4)
            fields = (("inputs", "Inputs"), ("outputs", "Outputs"), ("constraints", "Physics constraints"), ("supported_models", "Supported models"))
            for col, (key, label) in zip(cols, fields, strict=True):
                col.markdown(f"**{label}**")
                col.write(", ".join(summary[key]) if summary[key] else "Not specified")
            with st.expander("Full definition", icon=":material/description:"):
                try:
                    detail = client.template(summary["template_id"])
                except ApiError as exc:
                    show_error(exc)
                    continue
                st.markdown(f"**Data source:** {detail.get('data_source') or 'Not specified'}")
                st.markdown("**Sweep configuration**")
                st.json(detail.get("sweep") or {}, expanded=False)
                st.markdown(f"**Figures of merit:** {', '.join(detail['figures_of_merit']) or 'Not specified'}")
                st.markdown(f"**Capabilities:** {', '.join(detail['capabilities']) or 'Not specified'}")
                if detail.get("card_markdown"):
                    st.divider()
                    st.markdown(detail["card_markdown"])
                else:
                    st.caption("TEMPLATE_CARD.md missing.")
