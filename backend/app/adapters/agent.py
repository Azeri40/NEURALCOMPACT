"""Adapters to Ruslan's LLM agent (PDF §8.5, §13.4, §13.5).

Modes
-----
* ``direct`` – import ``run_agent`` from ``AGENT_MODULE`` (default: the team agent
  ``backend.app.agent.orchestrator``; the PDF name ``agent.loop`` also works) and call
  it in a worker thread.
* ``http``   – POST to a private agent service (``AGENT_BASE_URL``).
* ``file``   – Variant B file bridge: ``agent/inbox/<id>.json`` → worker →
  ``agent/outbox/<id>.json``.
* ``dev``    – development-only adapter, allowed only when
  ``COMPACTAI_MODE=development``. Every reply is labelled as a fixture.
* ``disabled`` – default; chat returns "Agent unavailable".

A failing real agent never falls back to a fake successful reply.
"""

from __future__ import annotations

import concurrent.futures
import importlib
import inspect
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx

from ..exceptions import AgentProtocolError, AgentTimeoutError, AgentUnavailableError
from ..schemas import ChatRequest, ToolTraceItem, is_valid_run_id
from ..security import redact_obj, redact_text

log = logging.getLogger("compactai.agent")

MAX_OBSERVATION_CHARS = 20_000
MAX_TRACE_ITEMS = 50
MAX_REPLY_BYTES = 2 * 1024 * 1024
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{8,80}$")
_JOB_ID_RE = re.compile(r"^[0-9]{1,12}(_[0-9]{1,6})?$")


@dataclass
class AgentReply:
    request_id: str
    session_id: str
    status: str  # completed | pending | error
    answer: str | None = None
    tool_trace: list[ToolTraceItem] = field(default_factory=list)
    run_ids: list[str] = field(default_factory=list)
    job_ids: list[str] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    agent_ungrounded: list[str] | None = None
    error: str | None = None
    development_fixture: bool = False


# ---------------------------------------------------------------------------
# Normalisation of whatever object the agent returns
# ---------------------------------------------------------------------------
def _to_mapping(obj: Any) -> dict[str, Any]:
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "_asdict"):
        return obj._asdict()
    if hasattr(obj, "__dict__"):
        return dict(vars(obj))
    raise AgentProtocolError("The agent returned an unsupported result type.")


def _collect_ids(value: Any, run_ids: set[str], job_ids: set[str], depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"run_id", "run_ids"}:
                for rid in item if isinstance(item, list) else [item]:
                    if isinstance(rid, str) and is_valid_run_id(rid):
                        run_ids.add(rid)
            elif key in {"job_id", "job_ids"}:
                for jid in item if isinstance(item, list) else [item]:
                    if jid is not None and _JOB_ID_RE.match(str(jid)):
                        job_ids.add(str(jid))
            else:
                _collect_ids(item, run_ids, job_ids, depth + 1)
    elif isinstance(value, list):
        for item in value[:500]:
            _collect_ids(item, run_ids, job_ids, depth + 1)


def _bounded(value: Any) -> Any:
    """Keep observations as structured data but cap their serialised size."""
    try:
        text = json.dumps(value, default=str)
    except (TypeError, ValueError):
        return redact_text(str(value)[:MAX_OBSERVATION_CHARS])
    if len(text) <= MAX_OBSERVATION_CHARS:
        return redact_obj(json.loads(text))
    return {"truncated": True, "preview": redact_text(text[:MAX_OBSERVATION_CHARS])}


def normalize_trace_item(index: int, raw: Any) -> ToolTraceItem:
    item = _to_mapping(raw)
    tool = str(item.get("tool") or item.get("name") or item.get("tool_name") or "unknown")[:64]
    args = item.get("arguments", item.get("args", item.get("input", {})))
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {"raw": args[:2000]}
    if not isinstance(args, dict):
        args = {"value": args}
    observation = item.get("observation", item.get("output", item.get("result")))
    run_ids: set[str] = set()
    job_ids: set[str] = set()
    _collect_ids(observation, run_ids, job_ids)
    _collect_ids(args, run_ids, job_ids)
    _collect_ids({"run_id": item.get("run_id"), "job_id": item.get("job_id")}, run_ids, job_ids)
    status = str(item.get("status") or ("error" if item.get("error") else "ok")).lower()
    if status not in {"ok", "error", "rejected"}:
        status = "unknown"
    started = item.get("started_at") or item.get("timestamp")
    summary = item.get("output_summary") or item.get("summary")
    return ToolTraceItem(
        step=int(item.get("step", index + 1)) if str(item.get("step", "")).isdigit() else index + 1,
        tool=re.sub(r"[^A-Za-z0-9_]", "_", tool),
        arguments=redact_obj(args),
        status=status,
        output_summary=redact_text(str(summary))[:1000] if summary else None,
        observation=_bounded(observation),
        run_ids=sorted(run_ids),
        job_ids=sorted(job_ids),
        started_at=started if isinstance(started, datetime) else _parse_dt(started),
        duration_ms=item.get("duration_ms") if isinstance(item.get("duration_ms"), (int, float)) else None,
        error=redact_text(str(item["error"]))[:1000] if item.get("error") else None,
    )


def _parse_dt(value: Any) -> datetime | None:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def normalize_agent_result(raw: Any, *, request_id: str, session_id: str) -> AgentReply:
    """Validate and normalise an agent result (dict, Pydantic model or dataclass)."""
    data = _to_mapping(raw)
    answer = data.get("answer", data.get("final_answer", data.get("text")))
    if answer is not None and not isinstance(answer, str):
        raise AgentProtocolError("The agent's answer is not text.")
    trace_raw = data.get("tool_trace", data.get("trace", data.get("steps", [])))
    if not isinstance(trace_raw, list):
        raise AgentProtocolError("The agent's tool trace is not a list.")
    if answer is None and not trace_raw and not data.get("error"):
        raise AgentProtocolError("The agent returned neither an answer nor a tool trace.")
    trace = [normalize_trace_item(i, item) for i, item in enumerate(trace_raw[:MAX_TRACE_ITEMS])]

    run_ids: set[str] = set()
    job_ids: set[str] = set()
    for item in trace:
        run_ids.update(item.run_ids)
        job_ids.update(item.job_ids)
    _collect_ids({"run_ids": data.get("run_ids", []), "job_ids": data.get("job_ids", [])}, run_ids, job_ids)

    sources = []
    for src in data.get("sources", data.get("citations", [])) or []:
        if isinstance(src, dict) and isinstance(src.get("run_id"), str) and is_valid_run_id(src["run_id"]):
            sources.append({"run_id": src["run_id"], "artifact": src.get("artifact"), "label": src.get("label")})
            run_ids.add(src["run_id"])
        elif isinstance(src, str) and is_valid_run_id(src):
            sources.append({"run_id": src})
            run_ids.add(src)

    ungrounded = data.get("ungrounded_numbers", data.get("grounding_issues"))
    error = data.get("error")
    return AgentReply(
        request_id=request_id,
        session_id=session_id,
        status="error" if error and answer is None else "completed",
        answer=redact_text(answer) if answer else None,
        tool_trace=trace,
        run_ids=sorted(run_ids),
        job_ids=sorted(job_ids),
        sources=sources,
        agent_ungrounded=[str(x) for x in ungrounded] if isinstance(ungrounded, list) else None,
        error=redact_text(str(error))[:1000] if error else None,
    )


# ---------------------------------------------------------------------------
# Adapters
# ---------------------------------------------------------------------------
class AgentAdapter(Protocol):
    mode: str

    def is_available(self) -> bool: ...
    def ask(self, request_id: str, request: ChatRequest) -> AgentReply: ...
    def poll(self, request_id: str) -> AgentReply | None: ...


class DisabledAgent:
    mode = "disabled"

    def is_available(self) -> bool:
        return False

    def ask(self, request_id: str, request: ChatRequest) -> AgentReply:
        raise AgentUnavailableError()

    def poll(self, request_id: str) -> AgentReply | None:
        raise AgentUnavailableError()


class DirectAgent:
    """In-process call of ``<AGENT_MODULE>.run_agent(...)``.

    The team agent is ``backend.app.agent.orchestrator.run_agent(question, history)``;
    its arguments are matched by name after inspecting the signature.
    ``required_env`` lists environment variables without which the agent cannot run
    (the team agent needs ``ANTHROPIC_API_KEY``); if one is unset the agent is reported
    unavailable instead of failing on the first question.
    """

    mode = "direct"

    def __init__(
        self,
        timeout_s: float,
        module_name: str = "backend.app.agent.orchestrator",
        required_env: tuple[str, ...] = (),
    ) -> None:
        self.timeout_s = timeout_s
        self.module_name = module_name
        self.required_env = required_env
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="agent")
        self._func: Any = None
        self._lock = threading.Lock()

    def _load(self) -> Any:
        missing = [name for name in self.required_env if not os.environ.get(name)]
        if missing:
            log.warning("Agent unavailable: required environment variable(s) not set: %s", ", ".join(missing))
            raise AgentUnavailableError()
        with self._lock:
            if self._func is None:
                try:
                    module = importlib.import_module(self.module_name)
                    self._func = module.run_agent
                except Exception as exc:  # noqa: BLE001 - missing module, missing deps, import errors
                    log.warning("Agent unavailable: %s", type(exc).__name__)
                    raise AgentUnavailableError() from None
            return self._func

    def is_available(self) -> bool:
        try:
            self._load()
        except AgentUnavailableError:
            return False
        return True

    def _build_call(self, func: Any, request: ChatRequest) -> tuple[list[Any], dict[str, Any]]:
        # Plain {role, content} text turns: the shape the team agent passes to the LLM API.
        session = {
            "session_id": request.session_id,
            "history": [{"role": m.role, "content": m.content} for m in request.history],
        }
        params = inspect.signature(func).parameters
        names = list(params)
        kwargs: dict[str, Any] = {}
        if "question" in params:
            kwargs["question"] = request.question
        if "session" in params:
            kwargs["session"] = session
        if "session_id" in params:
            kwargs["session_id"] = request.session_id
        if "history" in params:
            kwargs["history"] = session["history"]
        if kwargs:
            return [], kwargs
        # Positional fallback: run_agent(question, session)
        return ([request.question, session][: max(1, len(names))]), {}

    def ask(self, request_id: str, request: ChatRequest) -> AgentReply:
        func = self._load()
        args, kwargs = self._build_call(func, request)
        future = self._executor.submit(func, *args, **kwargs)
        try:
            result = future.result(timeout=self.timeout_s)
        except concurrent.futures.TimeoutError:
            raise AgentTimeoutError(f"The agent did not answer within {self.timeout_s:.0f} s.") from None
        except Exception as exc:  # noqa: BLE001 - the agent's own failure must surface as an error state
            log.warning("Agent raised %s", type(exc).__name__)
            raise AgentProtocolError(f"The agent failed while answering ({type(exc).__name__}).") from None
        return normalize_agent_result(result, request_id=request_id, session_id=request.session_id)

    def poll(self, request_id: str) -> AgentReply | None:
        return None


class HttpAgent:
    """Private HTTP agent service. Contract: ``POST {base}/run_agent`` → AgentResult JSON."""

    mode = "http"

    def __init__(self, base_url: str, timeout_s: float, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self._client = httpx.Client(timeout=httpx.Timeout(timeout_s, connect=5.0), transport=transport)
        self._health: tuple[float, bool] | None = None

    def is_available(self) -> bool:
        now = time.monotonic()
        if self._health and now - self._health[0] < 10:
            return self._health[1]
        try:
            ok = self._client.get(f"{self.base_url}/health", timeout=2.0).status_code == 200
        except httpx.HTTPError:
            ok = False
        self._health = (now, ok)
        return ok

    def ask(self, request_id: str, request: ChatRequest) -> AgentReply:
        payload = {
            "request_id": request_id,
            "question": request.question,
            "session_id": request.session_id,
            "history": [m.model_dump() for m in request.history],
        }
        try:
            response = self._client.post(f"{self.base_url}/run_agent", json=payload)
        except httpx.TimeoutException:
            raise AgentTimeoutError(f"The agent did not answer within {self.timeout_s:.0f} s.") from None
        except httpx.HTTPError:
            raise AgentUnavailableError() from None
        if response.status_code >= 500 or response.status_code in (404, 503):
            raise AgentUnavailableError()
        if response.status_code != 200:
            raise AgentProtocolError(f"The agent service replied with HTTP {response.status_code}.")
        if len(response.content) > MAX_REPLY_BYTES:
            raise AgentProtocolError("The agent reply is too large.")
        try:
            data = response.json()
        except ValueError:
            raise AgentProtocolError("The agent reply is not valid JSON.") from None
        return normalize_agent_result(data, request_id=request_id, session_id=request.session_id)

    def poll(self, request_id: str) -> AgentReply | None:
        return None


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    """Write JSON so readers never see a partial file (temp file + ``os.replace``)."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


class FileBridgeAgent:
    """Variant B: request/response JSON files exchanged with the agent worker job."""

    mode = "file"
    SCHEMA_VERSION = 1

    def __init__(self, inbox: Path, outbox: Path, wait_s: float, poll_interval_s: float) -> None:
        self.inbox = Path(inbox)
        self.outbox = Path(outbox)
        self.wait_s = wait_s
        self.poll_interval_s = poll_interval_s

    def is_available(self) -> bool:
        return self.inbox.is_dir() and self.outbox.is_dir() and os.access(self.inbox, os.W_OK)

    def _paths(self, request_id: str) -> tuple[Path, Path]:
        if not REQUEST_ID_RE.match(request_id):
            raise AgentProtocolError("Invalid request id.")
        return self.inbox / f"{request_id}.json", self.outbox / f"{request_id}.json"

    def ask(self, request_id: str, request: ChatRequest) -> AgentReply:
        if not self.is_available():
            raise AgentUnavailableError()
        inbox_path, _ = self._paths(request_id)
        existing = self.poll(request_id)
        if existing is not None:
            return existing  # duplicate request: answer already available
        if not inbox_path.exists():  # duplicate protection: never rewrite a submitted request
            atomic_write_json(
                inbox_path,
                {
                    "schema_version": self.SCHEMA_VERSION,
                    "request_id": request_id,
                    "question": request.question,
                    "session_id": request.session_id,
                    "history": [m.model_dump() for m in request.history],
                    "created_at": datetime.now(UTC).isoformat(),
                },
            )
        deadline = time.monotonic() + self.wait_s
        while time.monotonic() < deadline:  # bounded polling
            reply = self.poll(request_id)
            if reply is not None:
                return reply
            time.sleep(self.poll_interval_s)
        return AgentReply(request_id=request_id, session_id=request.session_id, status="pending")

    def poll(self, request_id: str) -> AgentReply | None:
        inbox_path, outbox_path = self._paths(request_id)
        if not outbox_path.is_file():
            if not inbox_path.exists() and not self.inbox.is_dir():
                raise AgentUnavailableError()
            return None
        if outbox_path.stat().st_size > MAX_REPLY_BYTES:
            raise AgentProtocolError("The agent reply is too large.")
        try:
            data = json.loads(outbox_path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None  # not fully written yet; the caller keeps polling within its bound
        if not isinstance(data, dict):
            raise AgentProtocolError("The agent reply is not a JSON object.")
        if data.get("request_id") not in (None, request_id):
            raise AgentProtocolError("The agent reply does not match the request id.")
        session_id = str(data.get("session_id") or "default")[:64]
        return normalize_agent_result(data, request_id=request_id, session_id=session_id)

    def has_request(self, request_id: str) -> bool:
        inbox_path, outbox_path = self._paths(request_id)
        return inbox_path.exists() or outbox_path.exists()


class DevelopmentAgent:
    """DEVELOPMENT / TEST FIXTURE adapter. Never used outside development mode.

    It performs real, deterministic read-only lookups against the RunStore (the
    "tools") so that the UI flow can be exercised end to end. It does not use an
    LLM and its text never contains a scientific value.
    """

    mode = "dev"

    def __init__(self, store: Any) -> None:
        self.store = store

    def is_available(self) -> bool:
        return True

    def ask(self, request_id: str, request: ChatRequest) -> AgentReply:
        runs = self.store.list_runs(None)
        completed = [r for r in runs if r.status.value == "completed"]
        trace = [
            ToolTraceItem(
                step=1, tool="list_experiments", arguments={"limit": 20}, status="ok",
                output_summary=f"{len(runs)} run(s) recorded",
                observation={"run_ids": [r.run_id for r in runs[:20]], "count": len(runs)},
                run_ids=[r.run_id for r in runs[:20]],
            )
        ]
        run_ids: list[str] = []
        if completed:
            latest = max(completed, key=lambda r: (r.started_at or r.created_at or datetime.min.replace(tzinfo=UTC)))
            run_ids = [latest.run_id]
            trace.append(
                ToolTraceItem(
                    step=2, tool="get_experiment_results", arguments={"run_id": latest.run_id}, status="ok",
                    output_summary="Result card rendered from run artifacts", observation={"run_id": latest.run_id},
                    run_ids=[latest.run_id],
                )
            )
            answer = (
                "[DEVELOPMENT ADAPTER — not a live agent] Your question was not sent to an LLM. "
                f"There are {len(runs)} recorded run(s); the most recent completed run is {latest.run_id}. "
                "Its recorded values are shown in the result card below."
            )
        else:
            answer = "[DEVELOPMENT ADAPTER — not a live agent] No completed runs are recorded yet."
        return AgentReply(
            request_id=request_id, session_id=request.session_id, status="completed", answer=answer,
            tool_trace=trace, run_ids=run_ids, development_fixture=True,
        )

    def poll(self, request_id: str) -> AgentReply | None:
        return None


def build_agent(settings: Any, store: Any) -> AgentAdapter:
    mode = settings.agent_mode
    if mode == "direct":
        required = ("ANTHROPIC_API_KEY",) if settings.agent_module == "backend.app.agent.orchestrator" else ()
        return DirectAgent(settings.agent_timeout_s, settings.agent_module, required)
    if mode == "http":
        return HttpAgent(settings.agent_base_url, settings.agent_timeout_s)
    if mode == "file":
        return FileBridgeAgent(
            settings.agent_inbox_dir, settings.agent_outbox_dir,
            wait_s=min(settings.agent_timeout_s, 25.0), poll_interval_s=settings.agent_poll_interval_s,
        )
    if mode == "dev":
        if settings.mode != "development":
            raise ValueError("The development agent adapter is only allowed in development mode.")
        return DevelopmentAgent(store)
    return DisabledAgent()
