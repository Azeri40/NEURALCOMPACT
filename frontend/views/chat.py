"""AI Chat / Research Workspace, plus the structured-config fallback (PDF §19)."""

from __future__ import annotations

import uuid

import streamlit as st

from ..api_client import ApiError, get_client
from ..components.error_panel import show_error
from ..components.experiment_card import result_card
from ..components.provenance import run_link
from ..components.tool_trace import tool_trace
from ..session import chat_history, session_id

SUGGESTIONS = [
    "Build a physics-constrained neural compact model for an n-type FinFET.",
    "Compare Vth, SS and DIBL against the BSIM-CMG reference.",
    "Show the I–V characteristics of the selected experiment.",
    "Export the selected model to Verilog-A.",
]
TRUST = {
    "grounded": ("Every number in this answer matches a tool observation or recorded artifact.", "green", ":material/verified:"),
    "no_numbers": ("This answer contains no numbers; recorded values are in the result cards.", "gray", ":material/notes:"),
    "contains_unverified_numbers": (
        "UNVERIFIED: this answer contains numbers that no tool observation supports. Use the result cards, not the prose.",
        "red",
        ":material/gpp_bad:",
    ),
    "no_answer": ("The agent returned no answer text.", "gray", ":material/help:"),
}


def render_response(resp: dict, index: int) -> None:
    if resp.get("development_fixture"):
        st.caption(":material/science: DEVELOPMENT adapter — not a live LLM agent.")
    if resp["status"] == "pending":
        st.info(f"The agent is still working (request `{resp['request_id']}`).", icon=":material/hourglass_top:")
        return
    if resp.get("error"):
        st.error(resp["error"])
    if resp.get("answer"):
        text, color, icon = TRUST[resp["answer_trust"]]
        st.badge(text, color=color, icon=icon)
        st.markdown(resp["answer"])
        unverified = resp["grounding"]["ungrounded"] + (resp["grounding"].get("agent_reported_check") or [])
        if unverified:
            st.caption("Unsupported numbers: " + ", ".join(f"`{n}`" for n in unverified))
    tool_trace(resp.get("tool_trace", []))
    for card in resp.get("result_cards", []):
        result_card(card)
    for run_id in resp.get("run_ids", []):
        run_link(run_id, key=f"chat{index}")
    if resp.get("job_ids"):
        st.caption("Jobs: " + ", ".join(f"`{j}`" for j in resp["job_ids"]) + " — follow them on the Jobs page.")


def ask(question: str, request_key: str | None = None) -> None:
    history = chat_history()
    client = get_client()
    request_key = request_key or uuid.uuid4().hex[:24]
    prior = [{"role": m["role"], "content": m["content"]} for m in history if m.get("content")]
    history.append({"role": "user", "content": question, "request_key": request_key})
    try:
        with st.spinner("Waiting for the agent (tool calls can take a while)…"):
            resp = client.chat(question, session_id(), prior, request_key)
        history.append({"role": "assistant", "content": resp.get("answer") or "", "response": resp})
    except ApiError as exc:
        history.append({"role": "assistant", "content": "", "error": {"status": exc.status, "code": exc.code, "message": exc.message,
                                                                      "request_id": exc.request_id}, "retry": (question, request_key)})


def structured_fallback() -> None:
    client = get_client()
    with st.expander("Structured experiment (fallback when the LLM is unavailable)", icon=":material/tune:"):
        st.caption("Builds the same ExperimentConfig the agent would. Validation uses Ruslan's schema when available; "
                   "GPU submission is possible only through the approved Job Gateway and needs explicit confirmation.")
        with st.form("cai_structured"):
            c = st.columns(3)
            template = c[0].selectbox("Template", ["finfet_n", "finfet_p", "rram_quasistatic"])
            model = c[1].selectbox("Model", ["pcnn_hard", "pcnn_sobolev", "pinn_soft", "mlp", "lgbm", "poly_ridge"])
            split = c[2].selectbox("Split", ["curve_holdout", "geometry_holdout"])
            d = st.columns(3)
            epochs = d[0].number_input("Epochs", min_value=1, max_value=20000, value=4000)
            seed = d[1].number_input("Seed", min_value=0, max_value=10_000, value=0)
            minutes = d[2].number_input("Max GPU minutes", min_value=1, max_value=480, value=60)
            validate = st.form_submit_button("Validate configuration")
        if validate:
            config = {"template": template, "model": model, "split": split, "epochs": int(epochs), "seed": int(seed), "max_gpu_minutes": int(minutes)}
            try:
                st.session_state["cai_validated"] = client.validate_experiment(config)
            except ApiError as exc:
                show_error(exc, context="Validation")
        result = st.session_state.get("cai_validated")
        if result:
            if not result["valid"]:
                st.error("Invalid configuration:\n\n" + "\n".join(f"- {e}" for e in result["errors"]))
                return
            st.success(f"Configuration valid (schema: {result['schema_source']}).")
            st.json(result["normalized_config"], expanded=False)
            if not result.get("validation_token"):
                st.info("Submission is not available: Ruslan's validator/Job Gateway did not issue a validation token.", icon=":material/lock:")
                return
            confirm = st.checkbox("I authorise spending GPU budget on this training job (announced in #gpu).")
            if st.button("Submit training job", type="primary", disabled=not confirm):
                try:
                    submitted = client.submit_experiment(result["normalized_config"], result["validation_token"])
                    st.success(f"Submitted job `{submitted['job_id']}`" + (f" for run `{submitted['run_id']}`" if submitted.get("run_id") else ""))
                except ApiError as exc:
                    show_error(exc, context="Submission")


def render() -> None:
    client = get_client()
    st.title("AI Research Workspace")
    st.caption("Ask the CompactAI agent. It only calls validated tools; every number shown below comes from a run artifact.")
    try:
        caps = client.capabilities()
    except ApiError as exc:
        show_error(exc, context="Backend")
        return
    if not caps["agent_available"]:
        st.warning("Agent unavailable — live integration is not currently connected. Browsing results, replay and the structured form still work.",
                   icon=":material/cloud_off:")

    history = chat_history()
    for index, message in enumerate(history):
        with st.chat_message(message["role"]):
            if message["role"] == "user":
                st.markdown(message["content"])
            elif "response" in message:
                render_response(message["response"], index)
                resp = message["response"]
                if resp["status"] == "pending" and st.button("Check again", key=f"poll-{index}", icon=":material/refresh:"):
                    try:
                        message["response"] = client.chat_status(resp["request_id"])
                    except ApiError as exc:
                        show_error(exc, context="Polling")
                    st.rerun()
            elif "error" in message:
                err = message["error"]
                show_error(ApiError(err["status"], err["code"], err["message"], err.get("request_id")), context="Agent")
                if err["code"] in {"agent_timeout", "backend_unreachable", "timeout"} and st.button("Retry (same request id, no duplicate)", key=f"retry-{index}"):
                    question, key = message["retry"]
                    del history[index - 1 : index + 1]
                    ask(question, key)
                    st.rerun()

    if not history:
        st.markdown("**Suggested research questions** — sent to the agent only when you click; nothing is pre-answered.")
        cols = st.columns(2)
        for i, text in enumerate(SUGGESTIONS):
            if cols[i % 2].button(text, key=f"sugg-{i}", disabled=not caps["agent_available"]):
                ask(text)
                st.rerun()

    question = st.chat_input("Describe your experiment…", max_chars=4000, disabled=not caps["agent_available"])
    if question:
        ask(question)
        st.rerun()
    if history and st.button("Clear conversation", type="tertiary", icon=":material/delete_sweep:"):
        history.clear()
        st.rerun()
    structured_fallback()
