"""Agent tool trace: which tool produced which observation (PDF §8.2, textbook §45.2)."""

from __future__ import annotations

import json

import streamlit as st

STATUS_ICON = {"ok": ":material/check:", "error": ":material/error:", "rejected": ":material/block:", "unknown": ":material/help:"}


def tool_trace(items: list[dict], *, expanded: bool = False) -> None:
    if not items:
        st.caption("No tool calls were recorded for this answer.")
        return
    with st.expander(f"Tool trace — {len(items)} call(s)", expanded=expanded, icon=":material/account_tree:"):
        for item in items:
            icon = STATUS_ICON.get(item.get("status", "unknown"), ":material/help:")
            st.markdown(f"{icon} **{item['step']}. `{item['tool']}`** — {item.get('output_summary') or item.get('status')}")
            if item.get("error"):
                st.error(item["error"])
            details = {"arguments": item.get("arguments", {}), "observation": item.get("observation")}
            st.code(json.dumps(details, indent=2, default=str)[:6000], language="json")
            if item.get("run_ids"):
                st.caption("Runs: " + ", ".join(f"`{r}`" for r in item["run_ids"]))
