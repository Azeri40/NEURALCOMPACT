"""Security tests: traversal, encoding tricks, size limits, auth, redaction, injection."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.exceptions import UnsafePathError
from backend.app.main import create_app
from backend.app.security import redact_obj, redact_text, validate_relative_path
from backend.app.settings import Settings
from tests.conftest import COMPLETED, RUNNING, make_settings

TRAVERSALS = [
    "../meta.json",
    "..%2fmeta.json",
    "..%252fmeta.json",
    "%2e%2e/meta.json",
    "spice/..%5c..%5cmeta.json",
    "..\\..\\meta.json",
    "C:\\Windows\\win.ini",
    "C:/Windows/win.ini",
    "%00meta.json",
    "spice/dc.csv%00.png",
    "\\\\server\\share\\x.json",
    "~/.ssh/id_rsa",
    ".env",
    "checkpoints/best.pt",
    "file.exe",
]


@pytest.mark.parametrize("path", TRAVERSALS)
def test_artifact_endpoint_rejects_attacks(client, path):
    response = client.get(f"/runs/{COMPLETED}/artifacts/{path}")
    assert response.status_code in (400, 403, 404), path
    body = response.json()
    assert body["error"]["code"] in {"unsafe_path", "artifact_forbidden", "artifact_not_found", "not_found"}
    assert "Users" not in response.text and "team" not in body["error"]["message"].lower()


def test_absolute_url_path_rejected(client):
    response = client.get(f"/runs/{COMPLETED}/artifacts//etc/passwd")
    assert response.status_code in (400, 404)


@pytest.mark.parametrize("bad", ["..", "../../etc", "a b", "x;rm -rf", "$(whoami)", "run`id`"])
def test_run_id_injection_rejected(client, bad):
    assert client.get(f"/runs/{bad}").status_code in (404, 422)


def test_errors_do_not_leak_paths(client, team):
    response = client.get("/runs/finfet_n-pcnn-20261218-143005-a1b2c3d")
    assert str(team["team_dir"]) not in response.text
    response = client.get("/ready")
    assert str(team["team_dir"]) not in response.text


def test_oversized_request_rejected(client):
    response = client.post("/chat", content=b"x" * (70 * 1024), headers={"content-type": "application/json"})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"


def test_question_validation(client):
    for payload in ({"question": ""}, {"question": "x" * 5000}, {"question": "hi\x00"}, {"question": "ok", "extra": 1},
                    {"question": "ok", "session_id": "../../x"}):
        assert client.post("/chat", json=payload).status_code == 422, payload


def test_malformed_json_body(client):
    response = client.post("/chat", content=b"{not json", headers={"content-type": "application/json"})
    assert response.status_code == 422


def test_auth_required_when_token_configured(team):
    settings = make_settings(team["team_dir"], API_TOKEN="team-shared-test-value-123")
    client = TestClient(create_app(settings))
    assert client.get("/health").status_code == 200  # liveness stays open
    assert client.get("/runs").status_code == 401
    assert client.get("/runs", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/runs", headers={"Authorization": "Bearer team-shared-test-value-123"}).status_code == 200
    assert client.get("/capabilities").json()["auth_required"] is True


def test_non_loopback_host_requires_token(team):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, TEAM_DIR=str(team["team_dir"]), API_HOST="0.0.0.0")
    Settings(_env_file=None, TEAM_DIR=str(team["team_dir"]), API_HOST="0.0.0.0", API_TOKEN="x" * 20)


def test_wildcard_cors_rejected(team):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, TEAM_DIR=str(team["team_dir"]), ALLOWED_ORIGINS="*")


def test_dev_agent_forbidden_outside_development(team):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, TEAM_DIR=str(team["team_dir"]), COMPACTAI_MODE="live", AGENT_MODE="dev")


def test_cors_only_for_allowed_origins(client):
    ok = client.options("/runs", headers={"Origin": "http://localhost:8501", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:8501"
    bad = client.options("/runs", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


def test_unauthorised_cancellation_refused(client):
    # No gateway: refused with 503, never attempted.
    response = client.post(f"/runs/{RUNNING}/cancel", json={"reason": "stop"})
    assert response.status_code == 503


@pytest.mark.parametrize("reason", ["", "x", "a" * 500, "stop\x07"])
def test_cancel_reason_validated(client, reason):
    assert client.post(f"/runs/{RUNNING}/cancel", json={"reason": reason}).status_code == 422


def test_redaction():
    text = "url http://10.10.0.1:8080/team17/?token=abcdef123456 Authorization: Bearer sk-abcdefghijklmnopqrstu COMPACTAI_JUPYTER_TOKEN=xyz"
    out = redact_text(text)
    assert "abcdef123456" not in out and "sk-abcdefghijklmnopqrstu" not in out and "xyz" not in out
    key = "-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n-----END OPENSSH PRIVATE KEY-----"
    assert "AAAA" not in redact_text(key)
    assert "PrivateKey = [REDACTED]" in redact_text("PrivateKey = abc+def=")
    obj = redact_obj({"api_key": "k", "nested": {"password": "p", "ok": "fine"}, "list": ["token=1"]})
    assert obj["api_key"] == "[REDACTED]" and obj["nested"]["password"] == "[REDACTED]" and obj["nested"]["ok"] == "fine"


@pytest.mark.parametrize("path", ["a/./b.json", "a/../b.json", "a\x01.json", "aux.json", "trailing. /x.json"])
def test_validate_relative_path_rejects(path):
    with pytest.raises(UnsafePathError):
        validate_relative_path(path)


def test_validate_relative_path_accepts_normal():
    assert validate_relative_path("spice/dc.csv").as_posix() == "spice/dc.csv"
