"""Artifact browser: manifest, safe viewing and download of allowlisted files."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ..api_client import ApiClient, ApiError
from .error_panel import show_error

TEXT_KINDS = {"verilog_a", "config", "text", "log", "script", "netlist", "json", "jsonl", "csv"}
MAX_PREVIEW = 200_000


def artifact_viewer(client: ApiClient, run_id: str, *, key: str) -> None:
    try:
        manifest = client.artifacts(run_id)
    except ApiError as exc:
        show_error(exc, context="Artifact manifest")
        return
    artifacts = manifest["artifacts"]
    st.caption(
        f"{len(artifacts)} file(s). Official layout: {sum(manifest['expected_present'].values())}/"
        f"{len(manifest['expected_present'])} present. Checkpoints are listed but never served."
    )
    frame = pd.DataFrame(
        [{"Path": a["path"], "Kind": a["kind"], "Size (bytes)": a["size_bytes"], "Downloadable": a["downloadable"], "Modified": a["modified_at"]} for a in artifacts]
    )
    st.dataframe(frame, hide_index=True, width="stretch")
    if manifest["missing"]:
        with st.expander(f"Not generated yet ({len(manifest['missing'])})", icon=":material/pending:"):
            st.write(", ".join(f"`{m}`" for m in manifest["missing"]))
    servable = [a for a in artifacts if a["downloadable"]]
    if not servable:
        return
    path = st.selectbox("View or download", [a["path"] for a in servable], key=f"{key}-pick")
    view_artifact(client, run_id, next(a for a in servable if a["path"] == path), key=key)


def view_artifact(client: ApiClient, run_id: str, artifact: dict, *, key: str) -> None:
    try:
        data = client.artifact_bytes(run_id, artifact["path"])
    except ApiError as exc:
        show_error(exc, context=artifact["path"])
        return
    filename = artifact["path"].rsplit("/", 1)[-1]
    st.download_button(f"Download {filename}", data=data, file_name=filename, mime=artifact["media_type"],
                       key=f"{key}-dl-{artifact['path']}", icon=":material/download:")
    if artifact["kind"] == "image":
        st.image(data, caption=f"{run_id}/{artifact['path']} (original artifact image)")
    elif artifact["kind"] in TEXT_KINDS:
        text = data[:MAX_PREVIEW].decode("utf-8", errors="replace")
        language = {"verilog_a": "verilog", "json": "json", "config": "yaml", "script": "bash"}.get(artifact["kind"])
        st.code(text, language=language, line_numbers=artifact["kind"] == "verilog_a")
        if len(data) > MAX_PREVIEW:
            st.caption("Preview truncated; download for the full file.")
    else:
        st.caption("Binary artifact — download only.")
