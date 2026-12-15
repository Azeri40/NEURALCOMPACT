"""Agent adapter tests: direct, HTTP (MockTransport), file bridge, dev adapter, grounding."""

from __future__ import annotations

import json
import sys
import threading
import time
import types

import httpx
import pytest

from backend.app.adapters.agent import (
    DirectAgent,
    FileBridgeAgent,
    HttpAgent,
    atomic_write_json,
    normalize_agent_result,
)
from backend.app.exceptions import AgentProtocolError
from backend.app.schemas import ChatRequest
from backend.app.services.chat_service import extract_numbers, ground_answer, is_grounded
from tests.conftest import COMPLETED, COMPLETED_MLP


class StubAgent:
    """Test adapter returning a fixed AgentResult dict through the real normaliser."""

    mode = "direct"

    def __init__(self, result):
        self.result = result

    def is_available(self):
        return True

    def ask(self, request_id, request):
        return normalize_agent_result(self.result, request_id=request_id, session_id=request.session_id)

    def poll(self, request_id):
        return None


def test_disabled_agent_message(client):
    response = client.post("/chat", json={"question": "Build a model"})
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "agent_unavailable"
    assert error["message"] == "Agent unavailable — live integration is not currently connected."
    assert client.get("/runs").status_code == 200  # rest of the app still works


def test_successful_multi_tool_response_with_result_cards(make_client):
    result = {
        "answer": f"Run {COMPLETED} reached SS = 66.9 mV/dec versus 66.4 mV/dec for the reference.",
        "tool_trace": [
            {"tool": "list_device_templates", "arguments": {}, "observation": [{"id": "finfet_n"}]},
            {"tool": "get_experiment_results", "arguments": {"run_id": COMPLETED}, "observation": {"run_id": COMPLETED, "ss": 66.9}},
            {"tool": "compare_experiments", "arguments": {"run_ids": [COMPLETED, COMPLETED_MLP]}, "observation": {"run_ids": [COMPLETED, COMPLETED_MLP]}},
        ],
    }
    body = make_client(agent=StubAgent(result)).post("/chat", json={"question": "Compare SS"}).json()
    assert body["status"] == "completed"
    assert len(body["tool_trace"]) == 3
    assert body["run_ids"] == sorted([COMPLETED, COMPLETED_MLP])
    assert {c["run_id"] for c in body["result_cards"]} == {COMPLETED, COMPLETED_MLP}
    assert body["answer_trust"] == "grounded"
    card = next(c for c in body["result_cards"] if c["run_id"] == COMPLETED)
    ss = next(m for m in card["metrics"] if m["name"] == "ss")
    assert ss["value"] == 66.9 and ss["provenance"]["artifact"] == "benchmark.json"


def test_fabricated_number_is_flagged_and_never_a_verified_card(make_client):
    result = {
        "answer": f"The hard-PCNN in {COMPLETED} has 99.7% accuracy and DIBL of 12.3 mV/V.",
        "tool_trace": [{"tool": "get_experiment_results", "arguments": {"run_id": COMPLETED}, "observation": {"run_id": COMPLETED}}],
    }
    body = make_client(agent=StubAgent(result)).post("/chat", json={"question": "How good is it?"}).json()
    assert body["answer_trust"] == "contains_unverified_numbers"
    assert {"99.7", "12.3"} <= set(body["grounding"]["ungrounded"])
    card_values = [m["value"] for c in body["result_cards"] for m in c["metrics"]]
    assert 99.7 not in card_values and 12.3 not in card_values
    dibl = next(m for m in body["result_cards"][0]["metrics"] if m["name"] == "dibl")
    assert dibl["value"] == 31.5  # the card shows the recorded value, not the LLM's claim


def test_agent_reported_grounding_issues_force_unverified(make_client):
    result = {"answer": "No numbers here.", "tool_trace": [], "ungrounded_numbers": ["42"]}
    body = make_client(agent=StubAgent(result)).post("/chat", json={"question": "x"}).json()
    assert body["answer_trust"] == "contains_unverified_numbers"
    assert body["grounding"]["agent_reported_check"] == ["42"]


@pytest.mark.parametrize("bad", [{"answer": 5}, {"tool_trace": "nope", "answer": "x"}, {}, "just text"])
def test_malformed_agent_results(bad):
    with pytest.raises(AgentProtocolError):
        normalize_agent_result(bad, request_id="req-12345678", session_id="s")


def test_trace_redacts_secrets_and_bounds_size():
    reply = normalize_agent_result(
        {"answer": "ok", "tool_trace": [{"tool": "x", "arguments": {"api_key": "secret-value"}, "observation": "y" * 50_000}]},
        request_id="req-12345678", session_id="s",
    )
    item = reply.tool_trace[0]
    assert item.arguments["api_key"] == "[REDACTED]"
    assert item.observation["truncated"] is True


def test_direct_agent_inspects_signature(monkeypatch):
    calls = {}

    def run_agent(question, session):
        calls["args"] = (question, session)
        return {"answer": "done", "tool_trace": []}

    module = types.ModuleType("fake_agent_loop")
    module.run_agent = run_agent
    monkeypatch.setitem(sys.modules, "fake_agent_loop", module)
    agent = DirectAgent(timeout_s=5, module_name="fake_agent_loop")
    reply = agent.ask("req-12345678", ChatRequest(question="hello", session_id="s1"))
    assert reply.answer == "done"
    assert calls["args"][0] == "hello" and calls["args"][1]["session_id"] == "s1"


def test_direct_agent_timeout(monkeypatch, make_client):
    module = types.ModuleType("slow_agent_loop")
    module.run_agent = lambda question, session: time.sleep(2)
    monkeypatch.setitem(sys.modules, "slow_agent_loop", module)
    agent = DirectAgent(timeout_s=0.2, module_name="slow_agent_loop")
    response = make_client(agent=agent).post("/chat", json={"question": "slow"})
    assert response.status_code == 504 and response.json()["error"]["code"] == "agent_timeout"


def test_direct_agent_missing_module_is_unavailable(make_client):
    response = make_client(agent=DirectAgent(timeout_s=1, module_name="no_such_agent_module")).post("/chat", json={"question": "x"})
    assert response.status_code == 503


def test_direct_agent_crash_is_error_not_fake_success(monkeypatch, make_client):
    module = types.ModuleType("crash_agent_loop")

    def run_agent(question, session):
        raise RuntimeError("boom")

    module.run_agent = run_agent
    monkeypatch.setitem(sys.modules, "crash_agent_loop", module)
    response = make_client(agent=DirectAgent(timeout_s=2, module_name="crash_agent_loop")).post("/chat", json={"question": "x"})
    assert response.status_code == 502 and response.json()["error"]["code"] == "agent_bad_response"


def test_http_agent_with_mock_transport(make_client):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/health"):
            return httpx.Response(200)
        seen["payload"] = json.loads(request.content)
        return httpx.Response(200, json={"answer": "ok", "tool_trace": [{"tool": "list_experiments", "observation": {"run_ids": [COMPLETED]}}]})

    agent = HttpAgent("http://agent.internal", timeout_s=5, transport=httpx.MockTransport(handler))
    body = make_client(agent=agent).post("/chat", json={"question": "list runs", "session_id": "abc"}).json()
    assert seen["payload"]["question"] == "list runs" and seen["payload"]["session_id"] == "abc"
    assert body["run_ids"] == [COMPLETED]
    assert agent.is_available()


@pytest.mark.parametrize(
    "response,code",
    [(httpx.Response(503), 503), (httpx.Response(400), 502), (httpx.Response(200, content=b"not json"), 502)],
)
def test_http_agent_failures(make_client, response, code):
    agent = HttpAgent("http://agent.internal", timeout_s=5, transport=httpx.MockTransport(lambda r: response))
    assert make_client(agent=agent).post("/chat", json={"question": "x"}).status_code == code


def test_http_agent_timeout(make_client):
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    agent = HttpAgent("http://agent.internal", timeout_s=1, transport=httpx.MockTransport(handler))
    assert make_client(agent=agent).post("/chat", json={"question": "x"}).status_code == 504


def _worker(inbox, outbox, delay=0.2):
    """Simulated agent worker: answers the first inbox request it sees."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        for request_file in inbox.glob("req-*.json"):
            request = json.loads(request_file.read_text(encoding="utf-8"))
            time.sleep(delay)
            atomic_write_json(
                outbox / request_file.name,
                {"request_id": request["request_id"], "session_id": request["session_id"],
                 "answer": "bridge ok", "tool_trace": [{"tool": "list_experiments", "observation": {"run_ids": [COMPLETED]}}]},
            )
            return
        time.sleep(0.05)


def test_file_bridge_round_trip(team, make_client):
    inbox, outbox = team["team_dir"] / "agent" / "inbox", team["team_dir"] / "agent" / "outbox"
    agent = FileBridgeAgent(inbox, outbox, wait_s=3, poll_interval_s=0.05)
    thread = threading.Thread(target=_worker, args=(inbox, outbox))
    thread.start()
    body = make_client(agent=agent).post("/chat", json={"question": "hi", "client_request_id": "abcdef1234"}).json()
    thread.join()
    assert body["status"] == "completed" and body["answer"] == "bridge ok"
    assert body["request_id"] == "req-abcdef1234"
    request = json.loads((inbox / "req-abcdef1234.json").read_text(encoding="utf-8"))
    assert request["question"] == "hi" and request["schema_version"] == 1
    assert not list(inbox.glob(".*.tmp"))  # atomic write left no temp files


def test_file_bridge_pending_then_poll_and_duplicate(team, make_client):
    inbox, outbox = team["team_dir"] / "agent" / "inbox", team["team_dir"] / "agent" / "outbox"
    client = make_client(agent=FileBridgeAgent(inbox, outbox, wait_s=0.1, poll_interval_s=0.05))
    first = client.post("/chat", json={"question": "hi", "client_request_id": "dup0000001"}).json()
    assert first["status"] == "pending"
    original = (inbox / "req-dup0000001.json").read_bytes()
    second = client.post("/chat", json={"question": "changed", "client_request_id": "dup0000001"}).json()
    assert second["status"] == "pending"
    assert (inbox / "req-dup0000001.json").read_bytes() == original  # duplicate did not rewrite
    assert client.get("/chat/req-dup0000001").json()["status"] == "pending"
    atomic_write_json(outbox / "req-dup0000001.json", {"request_id": "req-dup0000001", "answer": "late", "tool_trace": []})
    assert client.get("/chat/req-dup0000001").json()["answer"] == "late"
    assert client.get("/chat/req-unknown00").status_code == 404


def test_file_bridge_mismatched_reply(team, make_client):
    inbox, outbox = team["team_dir"] / "agent" / "inbox", team["team_dir"] / "agent" / "outbox"
    client = make_client(agent=FileBridgeAgent(inbox, outbox, wait_s=0.1, poll_interval_s=0.05))
    atomic_write_json(outbox / "req-mismatch01.json", {"request_id": "req-other", "answer": "x"})
    assert client.post("/chat", json={"question": "q", "client_request_id": "mismatch01"}).status_code == 502


def test_file_bridge_unavailable_without_dirs(tmp_path, make_client):
    agent = FileBridgeAgent(tmp_path / "no_in", tmp_path / "no_out", wait_s=0.1, poll_interval_s=0.05)
    assert make_client(agent=agent).post("/chat", json={"question": "q"}).status_code == 503


def test_dev_agent_is_labelled(make_client):
    body = make_client(AGENT_MODE="dev").post("/chat", json={"question": "anything"}).json()
    assert body["development_fixture"] is True and body["agent_mode"] == "dev"
    assert body["answer"].startswith("[DEVELOPMENT ADAPTER")
    assert body["answer_trust"] == "grounded"  # its only number (run count) comes from its own observation


def test_number_extraction_ignores_run_ids():
    assert extract_numbers(f"Run {COMPLETED} has SS 66.9 and 1e-7 A") == ["66.9", "1e-7"]


def test_grounding_tolerance_and_units():
    assert is_grounded(0.30, [0.3001])
    assert is_grounded(4.8, [0.048])  # fraction shown as percent
    assert is_grounded(0.05, [0.0512])  # displayed with fewer decimals
    assert not is_grounded(12.3, [31.5, 0.3])
    report = ground_answer("Vds = 50 V is invalid", "Use Vds = 50 V", [], [])
    assert report.ungrounded == []  # numbers from the user's own question are allowed
