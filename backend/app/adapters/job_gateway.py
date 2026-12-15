"""Integration with Ruslan's Job Gateway (``slurm/gateway.py``) and ``jobs.db``.

Safety contract:
* ``jobs.db`` is opened **read-only** (``mode=ro`` URI + ``PRAGMA query_only``).
  This backend never writes to Ruslan's database.
* The backend never executes ``sbatch``/``scancel``/``squeue`` itself. Mutations
  (cancel, submit) are delegated to the approved Gateway object, which applies
  its own allowlist, budget and ownership checks.
* The schema of ``jobs.db`` is not assumed: it is inspected at runtime and
  columns are mapped by name (see ``COLUMN_ALIASES``). Missing columns become
  ``None`` rather than invented values.
"""

from __future__ import annotations

import importlib
import inspect
import logging
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Protocol

from ..exceptions import GatewayRejectedError, GatewayUnavailableError
from ..schemas import BudgetStatus

log = logging.getLogger("compactai.gateway")

COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "job_id": ("job_id", "jobid", "slurm_job_id", "slurm_id", "id"),
    "run_id": ("run_id", "run"),
    "state": ("state", "status", "slurm_state"),
    "job_name": ("job_name", "name"),
    "owner": ("owner", "requester", "user", "submitted_by"),
    "gpu_slice": ("slice", "gres", "gpu_slice", "partition"),
    "submitted_at": ("submitted_at", "submit_time", "created_at", "submitted"),
    "started_at": ("started_at", "start_time", "started"),
    "ended_at": ("ended_at", "end_time", "finished_at", "ended"),
    "reason": ("reason", "pending_reason", "state_reason"),
    "cpus": ("cpus", "cpus_per_task", "n_cpus"),
    "mem": ("mem", "memory", "mem_gb"),
    "time_limit": ("time_limit", "timelimit", "requested_time", "max_minutes"),
    "elapsed_s": ("elapsed_s", "elapsed"),
    "template": ("template", "sbatch_template"),
}
MAX_ROWS = 2000


class JobsDbUnavailable(Exception):
    pass


_SQL_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


class JobsDbReader:
    """Read-only, schema-inspecting reader for the Gateway's SQLite ledger."""

    def __init__(self, db_path: Path, cache_ttl_s: float = 1.0) -> None:
        self.db_path = Path(db_path)
        self.cache_ttl_s = cache_ttl_s
        self._lock = threading.Lock()
        self._cache: tuple[float, list[dict[str, Any]]] | None = None

    def is_available(self) -> bool:
        return self.db_path.is_file()

    def _connect(self) -> sqlite3.Connection:
        if not self.is_available():
            raise JobsDbUnavailable("jobs.db not found")
        uri = f"file:{self.db_path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2.0, check_same_thread=False)
        conn.execute("PRAGMA query_only = ON")
        return conn

    @staticmethod
    def _pick_table(conn: sqlite3.Connection) -> tuple[str, dict[str, str]]:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        ordered = sorted(tables, key=lambda name: (name.lower() != "jobs", name))
        for table in ordered:
            if not _SQL_IDENTIFIER.match(table):
                continue  # only plain identifiers are ever interpolated into SQL
            columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]
            lower = {c.lower(): c for c in columns}
            mapping: dict[str, str] = {}
            for field, aliases in COLUMN_ALIASES.items():
                for alias in aliases:
                    if alias in lower:
                        mapping[field] = lower[alias]
                        break
            if "job_id" in mapping and ("state" in mapping or "run_id" in mapping):
                return table, mapping
        raise JobsDbUnavailable("jobs.db has no recognisable jobs table")

    def rows(self) -> list[dict[str, Any]]:
        """All job rows (newest first, bounded), as dicts keyed by canonical field names."""
        now = time.monotonic()
        with self._lock:
            if self._cache and now - self._cache[0] < self.cache_ttl_s:
                return self._cache[1]
        try:
            conn = self._connect()
        except sqlite3.Error as exc:
            raise JobsDbUnavailable(str(exc)) from None
        try:
            table, mapping = self._pick_table(conn)
            fields = list(mapping)
            select = ", ".join(f'"{mapping[f]}"' for f in fields)
            order_col = mapping.get("submitted_at") or mapping["job_id"]
            # Identifiers are validated plain names (table: _SQL_IDENTIFIER; columns: equal to our fixed
            # COLUMN_ALIASES up to case); no request data reaches this query. Opened read-only.
            query = f'SELECT {select} FROM "{table}" ORDER BY "{order_col}" DESC LIMIT {MAX_ROWS}'
            result = [dict(zip(fields, row, strict=False)) for row in conn.execute(query)]
        except sqlite3.Error as exc:
            raise JobsDbUnavailable(f"jobs.db is not readable: {type(exc).__name__}") from None
        finally:
            conn.close()
        for row in result:
            row["job_id"] = str(row["job_id"])
        with self._lock:
            self._cache = (now, result)
        return result


class GatewayAdapter(Protocol):
    mode: str

    def is_available(self) -> bool: ...
    def cancel(self, job_id: str, requester: str, reason: str) -> bool: ...
    def budget(self) -> BudgetStatus: ...
    def log_tail(self, job_id: str, n_lines: int = 50) -> list[str] | None: ...
    def submit(self, normalized_config: dict[str, Any], validation_token: str, requester: str) -> dict[str, Any]: ...
    def validate(self, config: dict[str, Any]) -> dict[str, Any] | None: ...


class DisabledGateway:
    """Used when no approved Gateway is configured: all mutations are refused."""

    mode = "disabled"

    def is_available(self) -> bool:
        return False

    def cancel(self, job_id: str, requester: str, reason: str) -> bool:
        raise GatewayUnavailableError()

    def budget(self) -> BudgetStatus:
        return BudgetStatus(available=False, message="GPU budget is reported only by the Job Gateway, which is not connected.")

    def log_tail(self, job_id: str, n_lines: int = 50) -> list[str] | None:
        return None

    def submit(self, normalized_config: dict[str, Any], validation_token: str, requester: str) -> dict[str, Any]:
        raise GatewayUnavailableError()

    def validate(self, config: dict[str, Any]) -> dict[str, Any] | None:
        return None


def _call_with_supported_kwargs(func: Any, **kwargs: Any) -> Any:
    """Call ``func`` passing only the keyword arguments its signature accepts."""
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return func(**kwargs)
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return func(**kwargs)
    return func(**{k: v for k, v in kwargs.items() if k in params})


class DirectGateway:
    """Calls Ruslan's ``slurm.gateway`` module in-process (Variant A).

    Expected interface (PDF §8.5 item 11): ``Gateway.cancel(job_id, requester)``,
    ``Gateway.submit(spec) -> JobRecord``, ``budget_remaining_minutes() -> int``.
    Signatures are inspected before calling; anything missing degrades to
    "unavailable" instead of failing open.
    """

    mode = "direct"

    def __init__(self, jobs_db_path: Path, module_name: str = "slurm.gateway") -> None:
        self.jobs_db_path = jobs_db_path
        self.module_name = module_name
        self._gateway: Any = None
        self._module: Any = None
        self._error: str | None = None
        self._lock = threading.Lock()

    def _load(self) -> Any:
        with self._lock:
            if self._gateway is not None:
                return self._gateway
            try:
                module = importlib.import_module(self.module_name)
                factory = getattr(module, "get_gateway", None) or module.Gateway
                self._gateway = _call_with_supported_kwargs(
                    factory, db_path=self.jobs_db_path, jobs_db=self.jobs_db_path, jobs_db_path=self.jobs_db_path
                )
                self._module = module
                self._error = None
            except Exception as exc:  # noqa: BLE001 - any import/constructor failure means "unavailable"
                self._error = type(exc).__name__
                log.warning("Job Gateway unavailable: %s", self._error)
                raise GatewayUnavailableError() from None
            return self._gateway

    def is_available(self) -> bool:
        try:
            self._load()
        except GatewayUnavailableError:
            return False
        return True

    def cancel(self, job_id: str, requester: str, reason: str) -> bool:
        gateway = self._load()
        try:
            result = _call_with_supported_kwargs(gateway.cancel, job_id=job_id, requester=requester, reason=reason)
        except (PermissionError, ValueError) as exc:
            raise GatewayRejectedError(f"The Job Gateway refused the cancellation: {exc}") from None
        return bool(result) if result is not None else True

    def budget(self) -> BudgetStatus:
        try:
            gateway = self._load()
        except GatewayUnavailableError:
            return DisabledGateway().budget()
        func = getattr(gateway, "budget_remaining_minutes", None) or getattr(self._module, "budget_remaining_minutes", None)
        if func is None:
            return BudgetStatus(available=False, source="slurm.gateway", message="Gateway exposes no budget function.")
        try:
            remaining = float(func())
        except Exception as exc:  # noqa: BLE001 - sacct may fail; report as unavailable
            return BudgetStatus(available=False, source="slurm.gateway", message=f"Budget query failed ({type(exc).__name__}).")
        open_jobs = None
        counter = getattr(gateway, "open_jobs", None) or getattr(gateway, "count_open_jobs", None)
        if callable(counter):
            try:
                open_jobs = int(counter())
            except Exception:  # noqa: BLE001
                open_jobs = None
        return BudgetStatus(available=True, remaining_minutes=remaining, open_jobs=open_jobs, max_open_jobs=8, source="slurm.gateway")

    def log_tail(self, job_id: str, n_lines: int = 50) -> list[str] | None:
        try:
            gateway = self._load()
        except GatewayUnavailableError:
            return None
        func = getattr(gateway, "log_tail", None) or getattr(gateway, "get_job_log_tail", None)
        if func is None:
            return None
        try:
            lines = _call_with_supported_kwargs(func, job_id=job_id, n_lines=min(n_lines, 50), n=min(n_lines, 50))
        except Exception:  # noqa: BLE001
            return None
        return [str(line)[:500] for line in (lines or [])][:50]

    def submit(self, normalized_config: dict[str, Any], validation_token: str, requester: str) -> dict[str, Any]:
        gateway = self._load()
        try:
            record = _call_with_supported_kwargs(
                gateway.submit,
                spec={"config": normalized_config, "validation_token": validation_token, "owner": requester},
                normalized_config=normalized_config,
                validation_token=validation_token,
                requester=requester,
            )
        except (PermissionError, ValueError) as exc:
            raise GatewayRejectedError(f"The Job Gateway refused the submission: {exc}") from None
        if hasattr(record, "model_dump"):
            record = record.model_dump()
        elif hasattr(record, "__dict__") and not isinstance(record, dict):
            record = dict(vars(record))
        if not isinstance(record, dict) or "job_id" not in record:
            raise GatewayRejectedError("The Job Gateway returned no job id.")
        return record

    def validate(self, config: dict[str, Any]) -> dict[str, Any] | None:
        """Use Ruslan's ``validate_experiment_config`` tool if it is importable."""
        try:
            module = importlib.import_module("tools.registry")
        except ImportError:
            return None
        call = getattr(module, "call", None)
        registry = getattr(module, "REGISTRY", None) or getattr(module, "registry", None)
        func = call or getattr(registry, "call", None)
        if func is None:
            return None
        result = func("validate_experiment_config", config)
        if hasattr(result, "model_dump"):
            result = result.model_dump()
        return result if isinstance(result, dict) else None


def build_gateway(mode: str, jobs_db_path: Path) -> GatewayAdapter:
    if mode == "direct":
        return DirectGateway(jobs_db_path)
    return DisabledGateway()
