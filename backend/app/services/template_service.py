"""Device template library: reads Tural's ``device_templates/<id>/template.yaml``.

Templates are read with ``yaml.safe_load``. A template is reported as
``available`` only when its YAML parses *and* declares a ready status (or has a
template card and no status). Everything else is ``incomplete`` or ``invalid``
so the UI never claims, for example, that RRAM support is complete merely
because a folder exists.
"""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from ..exceptions import InvalidInputError, NotFoundError, UnsafePathError
from ..schemas import TEMPLATE_ID_PATTERN, TemplateDetail, TemplateSummary
from ..security import resolve_within

MAX_TEMPLATE_BYTES = 512 * 1024
_READY = {"available", "ready", "implemented", "stable", "p0"}


def _names(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [str(k) for k in value][:50]
    if isinstance(value, list):
        out = []
        for item in value[:50]:
            if isinstance(item, dict):
                name = item.get("name") or item.get("id") or item.get("type")
                if name:
                    out.append(str(name))
            elif item is not None:
                out.append(str(item))
        return out
    if isinstance(value, str):
        return [value]
    return []


class TemplateService:
    def __init__(self, templates_dir: Path, cache_ttl_s: float = 5.0) -> None:
        self.templates_dir = Path(templates_dir)
        self.cache_ttl_s = cache_ttl_s
        self._lock = threading.Lock()
        self._cache: tuple[float, list[TemplateDetail]] | None = None

    def is_available(self) -> bool:
        return self.templates_dir.is_dir()

    def _load_all(self) -> list[TemplateDetail]:
        now = time.monotonic()
        with self._lock:
            if self._cache and now - self._cache[0] < self.cache_ttl_s:
                return self._cache[1]
        details: list[TemplateDetail] = []
        if self.is_available():
            for entry in sorted(self.templates_dir.iterdir()):
                if entry.is_symlink() or not entry.is_dir() or not re.fullmatch(TEMPLATE_ID_PATTERN, entry.name):
                    continue
                if not (entry / "template.yaml").is_file():
                    continue
                details.append(self._load(entry.name))
        with self._lock:
            self._cache = (now, details)
        return details

    def _read_text(self, template_id: str, name: str) -> str | None:
        try:
            path = resolve_within(self.templates_dir, PurePosixPath(template_id) / name)
        except (FileNotFoundError, UnsafePathError):
            return None
        if path.stat().st_size > MAX_TEMPLATE_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")

    def _load(self, template_id: str) -> TemplateDetail:
        card = self._read_text(template_id, "TEMPLATE_CARD.md") or self._read_text(template_id, "README.md")
        has_impl = self._read_text(template_id, "template.py") is not None
        text = self._read_text(template_id, "template.yaml")
        if text is None:
            return TemplateDetail(template_id=template_id, status="invalid", error="template.yaml is unreadable or too large.")
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError:
            return TemplateDetail(template_id=template_id, status="invalid", error="template.yaml is not valid YAML.", has_card=card is not None)
        if not isinstance(data, dict):
            return TemplateDetail(template_id=template_id, status="invalid", error="template.yaml is not a mapping.", has_card=card is not None)

        declared = str(data.get("status", "")).strip().lower()
        if declared:
            status = "available" if declared in _READY else "incomplete"
        else:
            # Team registry contract (neuralcompact/templates/registry.py): a template is
            # loadable when it has template.yaml *and* template.py.
            status = "available" if has_impl and card is not None else "incomplete"
        inputs = data.get("inputs") or data.get("input_features") or data.get("features")
        outputs = data.get("outputs") or data.get("targets") or data.get("output_targets")
        return TemplateDetail(
            template_id=template_id,
            device=_first_str(data, "device", "device_type", "family"),
            name=_first_str(data, "display_name", "name", "title"),
            status=status,
            description=_first_str(data, "description", "summary"),
            inputs=_names(inputs),
            outputs=_names(outputs),
            constraints=_names(data.get("constraints") or data.get("physics_constraints")),
            supported_models=_names(data.get("models") or data.get("supported_models")),
            data_sources=_names((data.get("data") or {}).get("sources") if isinstance(data.get("data"), dict) else None),
            has_card=card is not None,
            data_source=data.get("data_source") or data.get("data"),
            sweep=data.get("sweep") or data.get("sweeps") or ((data.get("data") or {}).get("sweep") if isinstance(data.get("data"), dict) else None),
            figures_of_merit=_names(data.get("fom") or data.get("figures_of_merit")
                                    or ((data.get("benchmark") or {}).get("metrics") if isinstance(data.get("benchmark"), dict) else None)),
            capabilities=_names(data.get("capabilities")),
            raw=data,
            card_markdown=card,
        )

    def list(self) -> list[TemplateSummary]:
        return [TemplateSummary(**d.model_dump(include=set(TemplateSummary.model_fields))) for d in self._load_all()]

    def get(self, template_id: str) -> TemplateDetail:
        if not re.fullmatch(TEMPLATE_ID_PATTERN, template_id):
            raise InvalidInputError("Invalid template_id format.")
        for detail in self._load_all():
            if detail.template_id == template_id:
                return detail
        raise NotFoundError(f"Template '{template_id}' was not found.")


def _first_str(data: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:2000]
    return None
