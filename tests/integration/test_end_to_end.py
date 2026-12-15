"""End-to-end (PDF §8.2 step 9) with a simulated agent worker on the official file bridge.

User question → POST /chat → FileBridgeAgent → worker (TEST DOUBLE of Ruslan's agent) →
run reference → artifacts via the API → Streamlit dashboard renders the same run.
Then: completed run → offline replay, with no agent and no gateway available.
"""

from __future__ import annotations

import json
import threading
import time

import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from backend.app.adapters.agent import FileBridgeAgent, atomic_write_json
from backend.app.main import create_app
from frontend import api_client
from frontend.settings import FrontendSettings
from tests.conftest import COMPLETED, make_settings


def agent_worker(inbox, outbox, metrics: dict, stop: threading.Event):
    """Answers like a tool-calling agent: it reads the real metrics via a 'tool' and cites the run."""
    while not stop.is_set():
        for request_file in inbox.glob("req-*.json"):
            request = json.loads(request_file.read_text(encoding="utf-8"))
            ss = next(m for m in metrics["benchmark"]["figures_of_merit"] if m["name"] == "ss")
            observation = {"run_id": COMPLETED, "ss": ss["value"], "unit": ss["unit"]}
            atomic_write_json(outbox / request_file.name, {
                "request_id": request["request_id"],
                "answer": f"Run {COMPLETED} reports SS = {ss['value']} {ss['unit']}. A fabricated RMSE of 0.123 A is not real.",
                "tool_trace": [{"tool": "get_metrics", "arguments": {"run_id": COMPLETED}, "observation": observation, "status": "ok"}],
                "run_ids": [COMPLETED],
            })
            request_file.rename(request_file.with_suffix(".done"))
            return
        time.sleep(0.02)


def test_question_to_dashboard(team, make_client, monkeypatch):
    inbox, outbox = team["team_dir"] / "agent" / "inbox", team["team_dir"] / "agent" / "outbox"
    client = make_client(agent=FileBridgeAgent(inbox, outbox, wait_s=5, poll_interval_s=0.05))
    metrics = client.get(f"/runs/{COMPLETED}/metrics").json()
    stop = threading.Event()
    worker = threading.Thread(target=agent_worker, args=(inbox, outbox, metrics, stop))
    worker.start()
    try:
        chat = client.post("/chat", json={"question": "What is the SS of the hard-PCNN run?", "client_request_id": "e2e0000001"}).json()
    finally:
        stop.set()
        worker.join()

    # 1. Answer links to the run; tool trace is shown; the invented number is flagged, the real one grounded.
    assert chat["status"] == "completed" and COMPLETED in chat["run_ids"]
    assert chat["tool_trace"][0]["tool"] == "get_metrics"
    assert chat["answer_trust"] == "contains_unverified_numbers"
    assert "0.123" in chat["grounding"]["ungrounded"]
    assert any(n for n in chat["grounding"]["grounded"])
    # 2. The deterministic result card carries the artifact value with provenance (not the LLM text).
    card = next(c for c in chat["result_cards"] if c["run_id"] == COMPLETED)
    rmse_in_card = [m for m in card["metrics"] if m["name"] == "rmse"]
    assert all(m["value"] != 0.123 for m in rmse_in_card)
    assert all(m["provenance"]["run_id"] == COMPLETED for m in card["metrics"] if m["value"] is not None)
    # 3. Artifact loading for the referenced run.
    artifacts = client.get(f"/runs/{COMPLETED}/artifacts").json()
    assert any(a["path"] == "benchmark.json" for a in artifacts["artifacts"])
    # 4. The dashboard renders the same run from the same API.
    fs = FrontendSettings(_env_file=None, API_BASE_URL="http://testserver")
    monkeypatch.setattr(api_client, "CLIENT_FACTORY", lambda: api_client.ApiClient(fs, http=client))

    def page():
        from frontend.views import dashboard

        dashboard.render()

    at = AppTest.from_function(page, default_timeout=60)
    at.query_params["run"] = COMPLETED
    at.run()
    assert not at.exception
    assert any(COMPLETED in m.value for m in at.markdown)


def test_offline_replay_without_agent_or_gateway(team, monkeypatch):
    app = create_app(make_settings(team["team_dir"], AGENT_MODE="disabled", GATEWAY_MODE="disabled"))
    client = TestClient(app)
    replay = client.get(f"/runs/{COMPLETED}/replay").json()
    assert replay["label"] == "REPLAY — Previously completed experiment."
    kinds = [e["kind"] for e in replay["events"]]
    assert kinds[0] == "config" and "training" in kinds and "benchmark" in kinds
    assert replay["tool_trace_available"] is True
    # No mutation happened: run folder unchanged and no job was submitted.
    before = sorted(p.relative_to(team["runs_dir"]).as_posix() for p in team["runs_dir"].rglob("*"))
    client.get(f"/runs/{COMPLETED}/replay")
    after = sorted(p.relative_to(team["runs_dir"]).as_posix() for p in team["runs_dir"].rglob("*"))
    assert before == after
    assert client.get("/capabilities").json()["agent_available"] is False


@pytest.mark.parametrize("status_run", ["_fixture-finfet_n-pcnn_hard-20261214-101500-ccccccc"])
def test_replay_refuses_unfinished_run(client, status_run):
    assert client.get(f"/runs/{status_run}/replay").status_code == 409
