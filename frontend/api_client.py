"""Typed HTTP client for the CompactAI Backend API.

The UI never reads ``runs/`` directly: every value comes through this client
from the backend, so the same provenance rules apply everywhere.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from .settings import FrontendSettings, get_frontend_settings


@dataclass
class ApiError(Exception):
    status: int
    code: str
    message: str
    request_id: str | None = None

    def __str__(self) -> str:
        return self.message


class ApiClient:
    def __init__(self, settings: FrontendSettings | None = None, http: httpx.Client | None = None) -> None:
        self.settings = settings or get_frontend_settings()
        headers = {"X-CompactAI-User": self.settings.user}
        if self.settings.api_token is not None:
            headers["Authorization"] = f"Bearer {self.settings.api_token.get_secret_value()}"
        if http is None:
            http = httpx.Client(base_url=self.settings.api_base_url, timeout=self.settings.request_timeout_s)
        http.headers.update(headers)
        self.http = http

    # -- transport -------------------------------------------------------
    def _request(self, method: str, url: str, *, timeout: float | None = None, **kwargs: Any) -> httpx.Response:
        try:
            if timeout is not None:
                kwargs["timeout"] = timeout
            response = self.http.request(method, url, **kwargs)
        except httpx.TimeoutException:
            raise ApiError(504, "timeout", "The backend did not respond in time.") from None
        except httpx.HTTPError:
            raise ApiError(0, "backend_unreachable", "Backend unreachable — start it with `python scripts/run_local.py`.") from None
        if response.status_code >= 400:
            try:
                error = response.json()["error"]
                raise ApiError(response.status_code, error.get("code", "error"), error.get("message", "Request failed."), error.get("request_id"))
            except (ValueError, KeyError, TypeError):
                raise ApiError(response.status_code, "http_error", f"Backend returned HTTP {response.status_code}.") from None
        return response

    def _json(self, method: str, url: str, **kwargs: Any) -> Any:
        return self._request(method, url, **kwargs).json()

    @staticmethod
    def _rid(run_id: str) -> str:
        return quote(run_id, safe="")

    # -- endpoints -------------------------------------------------------
    def health(self) -> dict:
        return self._json("GET", "/health")

    def ready(self) -> dict:
        return self._json("GET", "/ready")

    def capabilities(self) -> dict:
        return self._json("GET", "/capabilities")

    def runs(self, **params: Any) -> dict:
        return self._json("GET", "/runs", params={k: v for k, v in params.items() if v not in (None, "", [])})

    def run(self, run_id: str) -> dict:
        return self._json("GET", f"/runs/{self._rid(run_id)}")

    def loss(self, run_id: str) -> dict:
        return self._json("GET", f"/runs/{self._rid(run_id)}/loss")

    def metrics(self, run_id: str) -> dict:
        return self._json("GET", f"/runs/{self._rid(run_id)}/metrics")

    def physics(self, run_id: str) -> dict:
        return self._json("GET", f"/runs/{self._rid(run_id)}/physics")

    def benchmark(self, run_id: str) -> dict:
        return self._json("GET", f"/runs/{self._rid(run_id)}/benchmark")

    def simulation(self, run_id: str) -> dict:
        return self._json("GET", f"/runs/{self._rid(run_id)}/simulation")

    def config(self, run_id: str) -> dict:
        return self._json("GET", f"/runs/{self._rid(run_id)}/config")

    def artifacts(self, run_id: str, hashes: bool = False) -> dict:
        return self._json("GET", f"/runs/{self._rid(run_id)}/artifacts", params={"hashes": hashes})

    def artifact_bytes(self, run_id: str, path: str) -> bytes:
        safe_path = "/".join(quote(part, safe="") for part in path.split("/"))
        return self._request("GET", f"/runs/{self._rid(run_id)}/artifacts/{safe_path}").content

    def table(self, run_id: str, path: str, max_rows: int = 20_000) -> dict:
        safe_path = "/".join(quote(part, safe="") for part in path.split("/"))
        return self._json("GET", f"/runs/{self._rid(run_id)}/table/{safe_path}", params={"max_rows": max_rows})

    def replay(self, run_id: str) -> dict:
        return self._json("GET", f"/runs/{self._rid(run_id)}/replay")

    def compare(self, run_ids: list[str]) -> dict:
        return self._json("POST", "/runs/compare", json={"run_ids": run_ids})

    def templates(self) -> list[dict]:
        return self._json("GET", "/templates")

    def template(self, template_id: str) -> dict:
        return self._json("GET", f"/templates/{quote(template_id, safe='')}")

    def jobs(self, **params: Any) -> dict:
        return self._json("GET", "/jobs", params={k: v for k, v in params.items() if v not in (None, "")})

    def job(self, job_id: str) -> dict:
        return self._json("GET", f"/jobs/{quote(job_id, safe='')}")

    def budget(self) -> dict:
        return self._json("GET", "/jobs/budget")

    def cancel(self, run_id: str, reason: str, job_id: str | None = None) -> dict:
        body = {"reason": reason} | ({"job_id": job_id} if job_id else {})
        return self._json("POST", f"/runs/{self._rid(run_id)}/cancel", json=body)

    def chat(self, question: str, session_id: str, history: list[dict], client_request_id: str) -> dict:
        body = {"question": question, "session_id": session_id, "history": history[-20:], "client_request_id": client_request_id}
        return self._json("POST", "/chat", json=body, timeout=self.settings.chat_timeout_s)

    def chat_status(self, request_id: str) -> dict:
        return self._json("GET", f"/chat/{quote(request_id, safe='')}")

    def validate_experiment(self, config: dict) -> dict:
        return self._json("POST", "/experiments/validate", json={"config": config})

    def submit_experiment(self, normalized_config: dict, validation_token: str) -> dict:
        return self._json(
            "POST", "/experiments/submit",
            json={"normalized_config": normalized_config, "validation_token": validation_token, "confirm_gpu_submission": True},
        )


# Test hook: tests replace this factory to route requests to an in-process app.
CLIENT_FACTORY: Callable[[], ApiClient] | None = None


def get_client() -> ApiClient:
    """One client per Streamlit server process (or the test override)."""
    if CLIENT_FACTORY is not None:
        return CLIENT_FACTORY()
    import streamlit as st

    @st.cache_resource(show_spinner=False)
    def _cached(base_url: str) -> ApiClient:
        return ApiClient()

    return _cached(get_frontend_settings().api_base_url)
