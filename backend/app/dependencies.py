"""Dependency wiring. One :class:`Container` per application instance (no globals)."""

from __future__ import annotations

import hmac
from dataclasses import dataclass

from fastapi import Depends, Header, Request

from .adapters.agent import AgentAdapter, build_agent
from .adapters.job_gateway import GatewayAdapter, JobsDbReader, build_gateway
from .exceptions import AuthenticationError
from .services.artifact_service import ArtifactService
from .services.chat_service import ChatService
from .services.comparison_service import ComparisonService
from .services.job_service import JobService
from .services.metrics_service import MetricsService
from .services.replay_service import ReplayService
from .services.run_service import RunService
from .services.template_service import TemplateService
from .settings import Settings
from .storage import RunStore


@dataclass
class Container:
    settings: Settings
    store: RunStore
    runs: RunService
    metrics: MetricsService
    artifacts: ArtifactService
    templates: TemplateService
    jobs: JobService
    gateway: GatewayAdapter
    agent: AgentAdapter
    chat: ChatService
    comparison: ComparisonService
    replay: ReplayService


def build_container(
    settings: Settings,
    *,
    agent: AgentAdapter | None = None,
    gateway: GatewayAdapter | None = None,
) -> Container:
    store = RunStore(
        settings.runs_path,
        max_json_bytes=settings.max_json_bytes,
        max_jsonl_bytes=settings.max_jsonl_bytes,
        max_csv_rows=settings.max_csv_rows,
        cache_ttl_s=settings.run_cache_ttl_s,
    )
    runs = RunService(store)
    metrics = MetricsService(store)
    gateway = gateway or build_gateway(settings.gateway_mode, settings.jobs_db)
    jobs = JobService(JobsDbReader(settings.jobs_db), gateway, runs)
    runs.job_status_lookup = jobs.latest_job_for_run
    agent = agent or build_agent(settings, store)
    return Container(
        settings=settings,
        store=store,
        runs=runs,
        metrics=metrics,
        artifacts=ArtifactService(store),
        templates=TemplateService(settings.templates_path),
        jobs=jobs,
        gateway=gateway,
        agent=agent,
        chat=ChatService(agent, metrics),
        comparison=ComparisonService(metrics),
        replay=ReplayService(runs, metrics),
    )


def get_container(request: Request) -> Container:
    return request.app.state.container


def require_auth(request: Request, authorization: str | None = Header(None, include_in_schema=False)) -> None:
    """Bearer-token check, active only when API_TOKEN is configured (shared deployment)."""
    token = request.app.state.container.settings.api_token
    if token is None:
        return
    expected = f"Bearer {token.get_secret_value()}"
    if not authorization or not hmac.compare_digest(authorization.encode(), expected.encode()):
        raise AuthenticationError("Missing or invalid API token.")


def get_requester(
    container: Container = Depends(get_container),
    x_compactai_user: str | None = Header(None, include_in_schema=False),
) -> str:
    """Identity used for ownership checks.

    Locally (no API_TOKEN) the requester is the configured LOCAL_USER. In a shared,
    token-protected deployment the client may state its team initials, because
    every caller has already authenticated with the team token; the Gateway
    re-checks ownership against jobs.db.
    """
    settings = container.settings
    if settings.api_token is not None and x_compactai_user:
        user = x_compactai_user.strip().lower()
        if user.isalpha() and 2 <= len(user) <= 8:
            return user
    return settings.local_user
