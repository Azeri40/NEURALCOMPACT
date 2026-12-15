"""Streamlit AppTest tests: each page renders against the real backend (in-process) and fixtures."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from backend.app.main import create_app
from frontend import api_client
from frontend.settings import FrontendSettings
from tests.conftest import COMPLETED, COMPLETED_MLP, FAILED, RUNNING, make_settings

TIMEOUT = 60


def _page_script(module: str) -> None:  # executed inside AppTest
    import importlib

    importlib.import_module(f"frontend.views.{module}").render()


def run_page(module: str, query: dict | None = None) -> AppTest:
    at = AppTest.from_function(_page_script, args=(module,), default_timeout=TIMEOUT)
    for key, value in (query or {}).items():
        at.query_params[key] = value
    return at.run()


@pytest.fixture()
def backend(team, monkeypatch):
    """Route the UI's ApiClient to an in-process FastAPI app over the fixture team dir."""

    def use(**overrides) -> TestClient:
        agent = overrides.pop("agent", None)
        app = create_app(make_settings(team["team_dir"], **overrides), agent=agent)
        http = TestClient(app)
        fs = FrontendSettings(_env_file=None, API_BASE_URL="http://testserver")
        monkeypatch.setattr(api_client, "CLIENT_FACTORY", lambda: api_client.ApiClient(fs, http=http))
        return http

    use()
    return use


def texts(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption] + [t.value for t in at.title]
    parts += [e.value for e in at.error] + [w.value for w in at.warning] + [i.value for i in at.info]
    return "\n".join(str(p) for p in parts)


def no_exceptions(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]


def test_home_shows_status_and_counts(backend):
    at = run_page("home")
    no_exceptions(at)
    assert "CompactAI" in texts(at)
    labels = {m.label: m.value for m in at.metric}
    assert labels["Recorded runs"] == "5"
    assert "DEVELOPMENT / TEST FIXTURE" in texts(at)


def test_home_backend_offline_shows_error(monkeypatch):
    fs = FrontendSettings(_env_file=None, API_BASE_URL="http://127.0.0.1:9", request_timeout_s=1)
    monkeypatch.setattr(api_client, "CLIENT_FACTORY", lambda: api_client.ApiClient(fs))
    at = run_page("home")
    no_exceptions(at)
    # Windows may time out instead of refusing the connection; both are explicit errors.
    assert any(("Backend unreachable" in e.value) or ("did not respond" in e.value) for e in at.error)


def test_experiments_table(backend):
    at = run_page("experiments")
    no_exceptions(at)
    assert len(at.dataframe) == 1
    assert len(at.dataframe[0].value) == 5


def test_dashboard_completed_run_shows_real_metadata_and_iv(backend):
    at = run_page("dashboard", {"run": COMPLETED})
    no_exceptions(at)
    body = texts(at)
    assert COMPLETED in body
    assert "Source:" in body and "metrics.jsonl" in body
    assert len(at.get("plotly_chart")) >= 3  # loss + transfer + output (+ physics)


def test_dashboard_failed_run_is_explicit(backend):
    at = run_page("dashboard", {"run": FAILED})
    no_exceptions(at)
    body = texts(at)
    assert "ended with status" in body
    assert "Not available" in body or "not generated" in body.lower() or "unreadable" in body.lower()


def test_dashboard_running_run_shows_progress(backend):
    at = run_page("dashboard", {"run": RUNNING})
    no_exceptions(at)
    assert any("Training progress" in str(p.proto.text) for p in at.get("progress")) or "Progress unknown" in texts(at)


def test_physics_page(backend):
    at = run_page("physics", {"run": COMPLETED})
    no_exceptions(at)
    assert "Overall physics" in str([b.proto for b in at.get("badge")]) or at.dataframe


def test_comparison_warns_on_incompatible_protocols(backend):
    at = AppTest.from_function(_page_script, args=("comparison",), default_timeout=TIMEOUT).run()
    at.multiselect[0].set_value([COMPLETED, COMPLETED_MLP]).run()
    no_exceptions(at)
    assert any("not directly comparable" in e.value for e in at.error)
    assert any("dataset" in w.value.lower() for w in at.warning)


def test_simulation_page_offers_verilog_a(backend):
    at = run_page("simulation", {"run": COMPLETED})
    no_exceptions(at)
    assert at.get("download_button")


def test_templates_page_flags_unavailable(backend):
    at = run_page("templates")
    no_exceptions(at)
    body = texts(at)
    assert "does not mean the implementation is complete" in body
    assert at.error  # broken_tpl invalid YAML


def test_jobs_page(backend):
    at = run_page("jobs")
    no_exceptions(at)
    assert at.dataframe


def test_replay_label_and_no_training(backend):
    at = run_page("replay", {"replay": COMPLETED})
    no_exceptions(at)
    assert any("REPLAY — Previously completed experiment." in e.value for e in at.error)
    show_all = next(b for b in at.button if b.label == "Show all")
    at = show_all.click().run()
    no_exceptions(at)
    assert "Original recorded results" in str([s.value for s in at.subheader])


def test_replay_without_trace_says_unavailable(backend):
    at = run_page("replay", {"replay": COMPLETED_MLP})
    no_exceptions(at)
    assert any("tool trace" in i.value.lower() for i in at.info)


def test_chat_agent_unavailable_message(backend):
    at = run_page("chat")
    no_exceptions(at)
    assert any("Agent unavailable — live integration is not currently connected." in w.value for w in at.warning)


def test_chat_with_development_agent(backend):
    backend(AGENT_MODE="dev", agent=None)
    at = run_page("chat")
    no_exceptions(at)
    at.chat_input[0].set_value("Show the benchmark of the hard PCNN run").run()
    no_exceptions(at)
    body = texts(at)
    assert "DEVELOPMENT adapter" in body


def test_settings_page_hides_token(backend, team, monkeypatch):
    backend(API_TOKEN="super-secret-token-value-123456")
    fs = FrontendSettings(_env_file=None, API_BASE_URL="http://testserver", API_TOKEN="super-secret-token-value-123456")
    http = TestClient(create_app(make_settings(team["team_dir"], API_TOKEN="super-secret-token-value-123456")))
    monkeypatch.setattr(api_client, "CLIENT_FACTORY", lambda: api_client.ApiClient(fs, http=http))
    at = run_page("settings")
    no_exceptions(at)
    assert "super-secret-token-value" not in texts(at)
    assert "value never displayed" in texts(at)


def test_full_app_navigation_and_replay_query(backend):
    at = AppTest.from_file("../../frontend/app.py", default_timeout=TIMEOUT)
    at.query_params["replay"] = COMPLETED
    at.run()
    no_exceptions(at)
    assert any("REPLAY" in e.value for e in at.error)

