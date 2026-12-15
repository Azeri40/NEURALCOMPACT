"""Results Storage: read-only access to ``runs/<run_id>/`` experiment artifacts.

Design rules (PDF §4 "Results Storage", §10.6 R7):

* **Read-only.** This module opens files only for reading. It has no method that
  creates, modifies or deletes anything under ``runs/``; completed scientific
  artifacts are write-once and stay immutable.
* **Contained.** Every client-supplied path goes through
  :func:`security.validate_relative_path` and :func:`security.resolve_within`:
  no ``..``, no absolute or Windows paths, no symbolic links, no hidden files.
* **Allowlisted.** Only known artifact types are served. Checkpoints and other
  pickle-based formats (``.pt``, ``.pkl``...) are listed but never served or
  deserialised.
* **Bounded.** JSON, JSONL, CSV and YAML reads have byte/row limits. A file that
  is still being written (partial JSON, truncated last JSONL line) is reported
  as unreadable or skipped, never "repaired" into a fabricated result.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from .exceptions import (
    ArtifactForbiddenError,
    ArtifactNotFoundError,
    ArtifactTooLargeError,
    CompactAIError,
    CorruptArtifactError,
    InvalidInputError,
    RunNotFoundError,
    UnsafePathError,
)
from .schemas import (
    ArtifactInfo,
    ArtifactManifest,
    Provenance,
    RunStatus,
    RunSummary,
    finite_or_none,
    is_valid_run_id,
)
from .security import resolve_within, validate_relative_path

# (kind, media type) for each servable extension.
ARTIFACT_TYPES: dict[str, tuple[str, str]] = {
    ".json": ("json", "application/json"),
    ".jsonl": ("jsonl", "application/x-ndjson"),
    ".csv": ("csv", "text/csv"),
    ".png": ("image", "image/png"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".va": ("verilog_a", "text/plain"),
    ".osdi": ("osdi_binary", "application/octet-stream"),
    ".yaml": ("config", "text/plain"),
    ".yml": ("config", "text/plain"),
    ".txt": ("text", "text/plain"),
    ".md": ("text", "text/plain"),
    ".log": ("log", "text/plain"),
    ".out": ("log", "text/plain"),
    ".sh": ("script", "text/plain"),
    ".cir": ("netlist", "text/plain"),
    ".sp": ("netlist", "text/plain"),
}
# Listed (so the UI can show they exist) but never served: they are pickle-based.
NON_SERVABLE_EXTENSIONS = {".pt", ".pth", ".ckpt", ".pkl", ".pickle", ".joblib", ".npy", ".npz", ".safetensors"}

# Official run layout (PDF §4, "Run artifact layout").
EXPECTED_LAYOUT: tuple[str, ...] = (
    "config.yaml",
    "meta.json",
    "metrics.jsonl",
    "checkpoints/best.pt",
    "checkpoints/last.pt",
    "physics_report.json",
    "benchmark.json",
    "export/model.va",
    "export/model.osdi",
    "export/export_report.json",
    "spice/dc.csv",
    "spice/inverter.csv",
    "spice/ro11.csv",
    "spice/spice_report.json",
    "figures/iv_transfer.png",
    "figures/iv_output.png",
    "figures/loss.png",
    "figures/gst.png",
    "reproduce.sh",
)
AVAILABILITY_KEYS: dict[str, str] = {
    "config": "config.yaml",
    "meta": "meta.json",
    "training_metrics": "metrics.jsonl",
    "physics_report": "physics_report.json",
    "benchmark": "benchmark.json",
    "verilog_a": "export/model.va",
    "export_report": "export/export_report.json",
    "spice_report": "spice/spice_report.json",
    "reproduce_script": "reproduce.sh",
    "agent_trace": "agent_trace.jsonl",
    # Team run record written by neuralcompact/runs.py (Ruslan): config, status,
    # metrics (the template benchmark report), training history, artifacts.
    "run_record": "run.json",
}
# Flat layout used by neuralcompact/pipeline.py for the Verilog-A export.
TEAM_VERILOG_A = "model.va"

RUN_ID_FORMAT = re.compile(
    r"^(?P<template>[a-z0-9_]+)-(?P<model>[a-z0-9_]+)-(?P<date>\d{8})-(?P<time>\d{4,6})-(?P<sha>[0-9a-f]{7,40})$"
)
MAX_LISTED_FILES = 5000
MAX_WALK_DEPTH = 5
_STATUS_SYNONYMS = {
    "done": RunStatus.completed,
    "complete": RunStatus.completed,
    "success": RunStatus.completed,
    "succeeded": RunStatus.completed,
    "finished": RunStatus.completed,
    "error": RunStatus.failed,
    "crashed": RunStatus.failed,
    "canceled": RunStatus.cancelled,
    "oom": RunStatus.out_of_memory,
    "node_fail": RunStatus.failed,
    "pd": RunStatus.queued,
    "r": RunStatus.running,
    "submitted": RunStatus.pending,
}


def normalize_status(raw: Any) -> RunStatus | None:
    """Map a recorded status string (meta.json, Slurm) to :class:`RunStatus`."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip().lower().replace(" ", "_")
    text = text.split("+")[0]  # e.g. Slurm "CANCELLED+"
    if text.startswith("cancelled_by"):
        return RunStatus.cancelled
    try:
        return RunStatus(text)
    except ValueError:
        return _STATUS_SYNONYMS.get(text)


def parse_datetime(value: Any) -> datetime | None:
    """Parse ISO-8601 strings or UNIX timestamps; return ``None`` when absent/invalid."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _first(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping and mapping[key] not in (None, ""):
            return mapping[key]
    return None


@dataclass(frozen=True)
class ArtifactBytes:
    """Raw artifact content plus the provenance of exactly these bytes."""

    data: bytes
    provenance: Provenance
    truncated: bool = False


@dataclass(frozen=True)
class ResolvedArtifact:
    """A validated, servable artifact path (for streaming downloads)."""

    path: Path
    relative: str
    media_type: str
    size_bytes: int


class RunStore:
    """Read-only view of the ``runs/`` directory."""

    def __init__(
        self,
        runs_dir: Path,
        *,
        max_json_bytes: int = 8 * 1024 * 1024,
        max_jsonl_bytes: int = 16 * 1024 * 1024,
        max_csv_rows: int = 200_000,
        cache_ttl_s: float = 2.0,
    ) -> None:
        self.runs_dir = Path(runs_dir)
        self.max_json_bytes = max_json_bytes
        self.max_jsonl_bytes = max_jsonl_bytes
        self.max_csv_rows = max_csv_rows
        self.cache_ttl_s = cache_ttl_s
        self._lock = threading.Lock()
        self._listing: tuple[float, list[str]] | None = None
        self._summaries: dict[str, tuple[tuple, RunSummary]] = {}

    # ------------------------------------------------------------------
    # Directory-level operations
    # ------------------------------------------------------------------
    def is_available(self) -> bool:
        """True if the runs directory exists and is readable."""
        try:
            return self.runs_dir.is_dir() and os.access(self.runs_dir, os.R_OK)
        except OSError:
            return False

    def run_ids(self) -> list[str]:
        """Valid run directory names, newest first by name. Cached for ``cache_ttl_s``."""
        now = time.monotonic()
        with self._lock:
            if self._listing and now - self._listing[0] < self.cache_ttl_s:
                return list(self._listing[1])
        ids: list[str] = []
        if self.is_available():
            try:
                with os.scandir(self.runs_dir) as entries:
                    for entry in entries:
                        if entry.name.startswith(".") or entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False) and is_valid_run_id(entry.name):
                            ids.append(entry.name)
            except OSError:
                ids = []
        ids.sort(reverse=True)
        with self._lock:
            self._listing = (now, ids)
        return list(ids)

    def run_dir(self, run_id: str) -> Path:
        """Return the directory of an existing run or raise :class:`RunNotFoundError`."""
        if not isinstance(run_id, str) or not is_valid_run_id(run_id):
            raise InvalidInputError("Invalid run_id format.")
        try:
            path = resolve_within(self.runs_dir, PurePosixPath(run_id))
        except FileNotFoundError:
            raise RunNotFoundError(f"Run '{run_id}' was not found.") from None
        except (UnsafePathError, OSError):
            raise RunNotFoundError(f"Run '{run_id}' was not found.") from None
        if not path.is_dir():
            raise RunNotFoundError(f"Run '{run_id}' was not found.")
        return path

    def exists(self, run_id: str) -> bool:
        try:
            self.run_dir(run_id)
        except (RunNotFoundError, InvalidInputError):
            return False
        return True

    # ------------------------------------------------------------------
    # Run metadata
    # ------------------------------------------------------------------
    def list_runs(self, filters: dict[str, Any] | None = None) -> list[RunSummary]:
        """Summaries of all runs, optionally filtered (see :meth:`matches`)."""
        summaries = []
        for run_id in self.run_ids():
            try:
                summaries.append(self.get_run(run_id))
            except (RunNotFoundError, InvalidInputError):
                continue  # deleted between listing and reading
        if filters:
            summaries = [s for s in summaries if self.matches(s, filters)]
        return summaries

    @staticmethod
    def matches(summary: RunSummary, filters: dict[str, Any]) -> bool:
        template = filters.get("template")
        model = filters.get("model")
        status = filters.get("status")
        query = (filters.get("q") or "").strip().lower()
        since: datetime | None = filters.get("since")
        until: datetime | None = filters.get("until")
        if template and summary.template != template:
            return False
        if model and summary.model != model:
            return False
        if status and summary.status.value != str(status):
            return False
        if query and query not in summary.run_id.lower():
            return False
        stamp = summary.started_at or summary.created_at
        if since and (stamp is None or stamp < since):
            return False
        return not (until and (stamp is None or stamp > until))

    def get_run(self, run_id: str) -> RunSummary:
        """Summary of one run; cached until any key file changes."""
        run_path = self.run_dir(run_id)
        signature = self._signature(run_path)
        with self._lock:
            cached = self._summaries.get(run_id)
            if cached and cached[0] == signature:
                return cached[1].model_copy(deep=True)
        summary = self._build_summary(run_id, run_path)
        with self._lock:
            self._summaries[run_id] = (signature, summary)
        return summary.model_copy(deep=True)

    @staticmethod
    def _signature(run_path: Path) -> tuple:
        parts: list[Any] = []
        for name in ("", *AVAILABILITY_KEYS.values(), TEAM_VERILOG_A):
            try:
                stat = (run_path / name).stat() if name else run_path.stat()
                parts.append((name, stat.st_mtime_ns, stat.st_size))
            except OSError:
                parts.append((name, None, None))
        return tuple(parts)

    def _build_summary(self, run_id: str, run_path: Path) -> RunSummary:
        meta, _ = self.read_meta(run_id, missing_ok=True, errors_ok=True)
        config, _ = self.read_config(run_id, missing_ok=True, errors_ok=True)
        record, _ = self.read_run_record(run_id)
        meta_source = "meta.json" if meta else "run.json"
        meta = meta or _meta_from_record(record)
        config = config or {}
        id_parts = RUN_ID_FORMAT.match(run_id)

        availability = {key: self._is_regular_file(run_path / rel) for key, rel in AVAILABILITY_KEYS.items()}
        if record is not None:
            report = record.get("metrics") if isinstance(record.get("metrics"), dict) else {}
            availability["config"] = availability["config"] or isinstance(record.get("config"), dict)
            availability["benchmark"] = availability["benchmark"] or bool(report)
            availability["physics_report"] = availability["physics_report"] or isinstance(report.get("physics"), list)
            history = (record.get("training") or {}).get("history") if isinstance(record.get("training"), dict) else None
            availability["training_metrics"] = availability["training_metrics"] or bool(history)
            availability["spice_report"] = availability["spice_report"] or isinstance(report.get("spice"), dict)
        availability["verilog_a"] = availability["verilog_a"] or self._is_regular_file(run_path / TEAM_VERILOG_A)
        availability["figures"] = (run_path / "figures").is_dir()
        availability["spice_curves"] = any(
            self._is_regular_file(run_path / "spice" / name) for name in ("dc.csv", "inverter.csv", "ro11.csv")
        )
        availability["checkpoint"] = self._is_regular_file(run_path / "checkpoints" / "best.pt")

        status = normalize_status(meta.get("status"))
        status_source = meta_source if status else "inferred"
        if status is None:
            status = RunStatus.completed if availability["benchmark"] else RunStatus.unknown

        started = parse_datetime(_first(meta, "start", "started_at", "start_time"))
        ended = parse_datetime(_first(meta, "end", "ended_at", "end_time", "finished_at"))
        created = parse_datetime(_first(meta, "created_at")) or started
        if created is None and id_parts:
            created = _datetime_from_run_id(id_parts["date"], id_parts["time"])
        duration = finite_or_none(_first(meta, "duration_s", "elapsed_s"))
        if duration is None and started and ended:
            duration = max((ended - started).total_seconds(), 0.0)
        seed = _first(meta, "seed")
        if seed is None:
            seed = config.get("seed")
        if seed is None and record is not None:
            training_cfg = (record.get("config") or {}).get("training") if isinstance(record.get("config"), dict) else None
            seed = training_cfg.get("seed") if isinstance(training_cfg, dict) else None

        return RunSummary(
            run_id=run_id,
            template=_as_str(_first(meta, "template")) or _as_str(config.get("template"))
            or (id_parts["template"] if id_parts else None),
            model=_as_str(_first(meta, "model")) or _as_str(config.get("model"))
            or (id_parts["model"] if id_parts else None),
            status=status,
            status_source=status_source,
            created_at=created,
            started_at=started,
            ended_at=ended,
            duration_s=duration,
            seed=seed if isinstance(seed, int) and not isinstance(seed, bool) else None,
            slurm_job_id=_as_str(_first(meta, "slurm_job_id", "job_id")),
            owner=_as_str(_first(meta, "owner")),
            dataset_hash=_as_str(_first(meta, "data_hash", "dataset_hash")),
            git_sha=_as_str(_first(meta, "git_sha", "git_commit")),
            availability=availability,
            is_fixture=run_id.startswith("_") or meta.get("fixture") is True,
        )

    @staticmethod
    def _is_regular_file(path: Path) -> bool:
        try:
            return path.is_file() and not path.is_symlink()
        except OSError:
            return False

    def read_meta(self, run_id: str, *, missing_ok: bool = False, errors_ok: bool = False):
        """Return ``(meta_dict | None, error_message | None)``."""
        return self._read_optional_json(run_id, "meta.json", missing_ok=missing_ok, errors_ok=errors_ok)

    def read_artifact_exists(self, run_id: str, path: str) -> bool:
        """True if ``path`` is a regular file inside the run (validated, no symlinks)."""
        try:
            self.resolve_artifact(run_id, path)
        except (CompactAIError, OSError):  # any refusal or absence means "not there"
            return False
        return True

    def read_run_record(self, run_id: str) -> tuple[dict[str, Any] | None, Provenance | None]:
        """The team run record ``run.json`` (neuralcompact/runs.py), or ``(None, None)``.

        A missing, partial or corrupt record is treated as absent: it is never repaired.
        """
        try:
            data, provenance = self.read_json(run_id, "run.json")
        except (ArtifactNotFoundError, CorruptArtifactError, ArtifactTooLargeError):
            return None, None
        return (data, provenance) if isinstance(data, dict) else (None, None)

    def read_config(self, run_id: str, *, missing_ok: bool = False, errors_ok: bool = False):
        """Return ``(config_dict | None, error_message | None)`` from config.yaml (safe YAML).

        Runs written by the team pipeline have no config.yaml; their resolved config is
        the ``config`` object of run.json.
        """
        try:
            data, _ = self.read_yaml(run_id, "config.yaml")
        except ArtifactNotFoundError:
            record, _ = self.read_run_record(run_id)
            if record is not None and isinstance(record.get("config"), dict):
                return record["config"], None
            if missing_ok:
                return None, None
            raise
        except (CorruptArtifactError, ArtifactTooLargeError) as exc:
            if errors_ok:
                return None, exc.message
            raise
        if not isinstance(data, dict):
            if errors_ok:
                return None, "config.yaml is not a mapping."
            raise CorruptArtifactError("config.yaml is not a mapping.")
        return data, None

    def _read_optional_json(self, run_id: str, rel: str, *, missing_ok: bool, errors_ok: bool):
        try:
            data, _ = self.read_json(run_id, rel)
        except ArtifactNotFoundError:
            if missing_ok:
                return None, None
            raise
        except (CorruptArtifactError, ArtifactTooLargeError) as exc:
            if errors_ok:
                return None, exc.message
            raise
        if not isinstance(data, dict):
            if errors_ok:
                return None, f"{rel} is not a JSON object."
            raise CorruptArtifactError(f"{rel} is not a JSON object.")
        return data, None

    # ------------------------------------------------------------------
    # Artifact access
    # ------------------------------------------------------------------
    def resolve_artifact(self, run_id: str, path: str) -> ResolvedArtifact:
        """Validate a client path and return a servable artifact (no content read)."""
        run_path = self.run_dir(run_id)
        relative = validate_relative_path(path)
        suffix = relative.suffix.lower()
        if suffix in NON_SERVABLE_EXTENSIONS:
            raise ArtifactForbiddenError("Checkpoint and pickle-based files are not served by the API.")
        if suffix not in ARTIFACT_TYPES:
            raise ArtifactForbiddenError("This artifact type is not served by the API.")
        try:
            resolved = resolve_within(run_path, relative)
        except FileNotFoundError:
            raise ArtifactNotFoundError(f"Artifact '{relative}' was not found in run '{run_id}'.") from None
        if not resolved.is_file():
            raise ArtifactNotFoundError(f"Artifact '{relative}' was not found in run '{run_id}'.")
        return ResolvedArtifact(
            path=resolved,
            relative=relative.as_posix(),
            media_type=ARTIFACT_TYPES[suffix][1],
            size_bytes=resolved.stat().st_size,
        )

    def read_artifact(self, run_id: str, path: str, *, max_bytes: int | None = None) -> ArtifactBytes:
        """Read an artifact fully (bounded). Use :meth:`iter_artifact` for large downloads."""
        artifact = self.resolve_artifact(run_id, path)
        limit = max_bytes if max_bytes is not None else self.max_json_bytes
        if artifact.size_bytes > limit:
            raise ArtifactTooLargeError(
                f"Artifact '{artifact.relative}' is larger than the {limit // 1024} KiB in-memory limit."
            )
        with open(artifact.path, "rb") as handle:
            data = handle.read(limit + 1)
        if len(data) > limit:
            raise ArtifactTooLargeError(f"Artifact '{artifact.relative}' grew beyond the read limit.")
        return ArtifactBytes(data=data, provenance=self._provenance(run_id, artifact.relative, data))

    def iter_artifact(self, artifact: ResolvedArtifact, chunk_size: int = 64 * 1024) -> Iterator[bytes]:
        """Stream an already-resolved artifact in chunks (bounded memory)."""
        with open(artifact.path, "rb") as handle:
            while chunk := handle.read(chunk_size):
                yield chunk

    def _provenance(self, run_id: str, relative: str, data: bytes, key: str | None = None) -> Provenance:
        return Provenance(
            run_id=run_id,
            artifact=relative,
            sha256=hashlib.sha256(data).hexdigest(),
            key=key,
            fixture=run_id.startswith("_"),
        )

    def read_json(self, run_id: str, path: str) -> tuple[Any, Provenance]:
        """Parse a JSON artifact. NaN/Infinity are accepted by the parser and later mapped to ``None``."""
        if not path.lower().endswith(".json"):
            raise InvalidInputError("Not a JSON artifact.")
        content = self.read_artifact(run_id, path)
        try:
            return json.loads(content.data.decode("utf-8")), content.provenance
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise CorruptArtifactError(
                f"Artifact '{path}' is unreadable (corrupt, or still being written)."
            ) from None

    def read_yaml(self, run_id: str, path: str) -> tuple[Any, Provenance]:
        """Parse a YAML artifact with ``yaml.safe_load`` only (no arbitrary object construction)."""
        if not path.lower().endswith((".yaml", ".yml")):
            raise InvalidInputError("Not a YAML artifact.")
        content = self.read_artifact(run_id, path, max_bytes=min(self.max_json_bytes, 2 * 1024 * 1024))
        try:
            return yaml.safe_load(content.data.decode("utf-8")), content.provenance
        except (UnicodeDecodeError, yaml.YAMLError):
            raise CorruptArtifactError(f"Artifact '{path}' is not valid YAML.") from None

    def read_jsonl(self, run_id: str, path: str) -> tuple[list[dict[str, Any]], Provenance, bool, int]:
        """Read JSON-lines records.

        Returns ``(records, provenance, truncated, skipped_lines)``. Files larger
        than ``max_jsonl_bytes`` are read from the tail (most recent records). A
        partially written last line, or any corrupt line, is skipped and counted.
        """
        if not path.lower().endswith(".jsonl"):
            raise InvalidInputError("Not a JSONL artifact.")
        artifact = self.resolve_artifact(run_id, path)
        truncated = artifact.size_bytes > self.max_jsonl_bytes
        with open(artifact.path, "rb") as handle:
            if truncated:
                handle.seek(artifact.size_bytes - self.max_jsonl_bytes)
            data = handle.read(self.max_jsonl_bytes)
        lines = data.split(b"\n")
        if truncated and lines:
            lines = lines[1:]  # first line is very likely cut in the middle
        records: list[dict[str, Any]] = []
        skipped = 0
        for line in lines:
            if not line.strip():
                continue
            try:
                record = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                skipped += 1
                continue
            if isinstance(record, dict):
                records.append(record)
            else:
                skipped += 1
        return records, self._provenance(run_id, artifact.relative, data), truncated, skipped

    def read_csv(self, run_id: str, path: str, *, max_rows: int | None = None):
        """Read a CSV artifact into ``(columns, rows, provenance, truncated)``.

        Numeric cells become floats; non-finite or non-numeric cells keep their
        text, empty cells become ``None``.
        """
        if not path.lower().endswith(".csv"):
            raise InvalidInputError("Not a CSV artifact.")
        limit = max_rows or self.max_csv_rows
        content = self.read_artifact(run_id, path, max_bytes=max(self.max_json_bytes, 32 * 1024 * 1024))
        try:
            text = content.data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise CorruptArtifactError(f"Artifact '{path}' is not UTF-8 text.") from None
        reader = csv.reader(io.StringIO(text))
        try:
            header = next(reader)
        except StopIteration:
            raise CorruptArtifactError(f"Artifact '{path}' is empty.") from None
        except csv.Error:
            raise CorruptArtifactError(f"Artifact '{path}' is not valid CSV.") from None
        columns = [col.strip() for col in header]
        rows: list[list[float | str | None]] = []
        truncated = False
        try:
            for raw in reader:
                if len(rows) >= limit:
                    truncated = True
                    break
                if not raw:
                    continue
                rows.append([_cell(value) for value in raw[: len(columns)]])
        except csv.Error:
            raise CorruptArtifactError(f"Artifact '{path}' is not valid CSV.") from None
        return columns, rows, content.provenance, truncated

    # ------------------------------------------------------------------
    # Manifests and hashes
    # ------------------------------------------------------------------
    def list_artifacts(self, run_id: str) -> list[ArtifactInfo]:
        """All regular files in the run (symlinks and hidden files excluded), bounded."""
        run_path = self.run_dir(run_id)
        items: list[ArtifactInfo] = []
        base_depth = len(run_path.parts)
        for root, dirs, files in os.walk(run_path, followlinks=False):
            root_path = Path(root)
            depth = len(root_path.parts) - base_depth
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (root_path / d).is_symlink())
            if depth >= MAX_WALK_DEPTH:
                dirs[:] = []
            for name in sorted(files):
                if name.startswith("."):
                    continue
                file_path = root_path / name
                if file_path.is_symlink() or not file_path.is_file():
                    continue
                suffix = file_path.suffix.lower()
                if suffix not in ARTIFACT_TYPES and suffix not in NON_SERVABLE_EXTENSIONS:
                    continue
                stat = file_path.stat()
                kind, media = ARTIFACT_TYPES.get(suffix, ("checkpoint", "application/octet-stream"))
                items.append(
                    ArtifactInfo(
                        path=file_path.relative_to(run_path).as_posix(),
                        kind=kind,
                        media_type=media,
                        size_bytes=stat.st_size,
                        modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
                        downloadable=suffix in ARTIFACT_TYPES,
                    )
                )
                if len(items) >= MAX_LISTED_FILES:
                    return items
        return items

    def artifact_sha256(self, run_id: str, path: str) -> str:
        """Streaming SHA-256 of one artifact (works for large files)."""
        artifact = self.resolve_artifact(run_id, path)
        digest = hashlib.sha256()
        for chunk in self.iter_artifact(artifact, chunk_size=1024 * 1024):
            digest.update(chunk)
        return digest.hexdigest()

    def manifest(self, run_id: str, *, with_hashes: bool = False) -> ArtifactManifest:
        """Artifact manifest plus completeness against the official layout."""
        artifacts = self.list_artifacts(run_id)
        if with_hashes:
            for item in artifacts:
                if item.downloadable:
                    item.sha256 = self.artifact_sha256(run_id, item.path)
        present = {a.path for a in artifacts}
        expected = {rel: rel in present for rel in EXPECTED_LAYOUT}
        missing = [rel for rel, ok in expected.items() if not ok and not rel.startswith("checkpoints/last")]
        return ArtifactManifest(
            run_id=run_id,
            artifacts=artifacts,
            expected_present=expected,
            missing=missing,
            complete=not missing,
            generated_at=datetime.now(UTC),
        )


def _cell(value: str) -> float | str | None:
    text = value.strip()
    if not text:
        return None
    number = finite_or_none(text)
    if number is not None:
        return number
    return text


def _meta_from_record(record: dict[str, Any] | None) -> dict[str, Any]:
    """Map a run.json record to the meta.json keys used by summaries."""
    if not record:
        return {}
    config = record.get("config") if isinstance(record.get("config"), dict) else {}
    model_cfg = config.get("model") if isinstance(config.get("model"), dict) else {}
    meta: dict[str, Any] = {
        "status": record.get("status"),
        "template": record.get("template"),
        "created_at": record.get("created_at"),
        "duration_s": record.get("wall_seconds"),
        "model": model_cfg.get("name") or model_cfg.get("type"),
    }
    data = record.get("data") if isinstance(record.get("data"), dict) else {}
    if data.get("source"):
        meta["data_source"] = data["source"]
    return {k: v for k, v in meta.items() if v is not None}


def _as_str(value: Any) -> str | None:
    if value is None or isinstance(value, (dict, list)):
        return None
    text = str(value).strip()
    return text[:200] or None


def _datetime_from_run_id(date: str, clock: str) -> datetime | None:
    fmt = "%Y%m%d%H%M%S" if len(clock) == 6 else "%Y%m%d%H%M"
    try:
        return datetime.strptime(date + clock, fmt).replace(tzinfo=UTC)
    except ValueError:
        return None
