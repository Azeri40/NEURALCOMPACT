"""Discover device templates under ``device_templates/``."""

from __future__ import annotations

import importlib.util
import os
import sys
from functools import lru_cache
from pathlib import Path

from .base import DeviceTemplate, load_spec

REPO_ROOT = Path(__file__).resolve().parents[2]


def templates_dir() -> Path:
    if "NC_TEMPLATES_DIR" in os.environ:
        return Path(os.environ["NC_TEMPLATES_DIR"])
    for candidate in (REPO_ROOT / "device_templates", Path.cwd() / "device_templates"):
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("device_templates/ not found; set NC_TEMPLATES_DIR")


def _load_template(folder: Path) -> DeviceTemplate:
    spec = load_spec(folder / "template.yaml")
    module_path = folder / "template.py"
    mod_name = f"nc_device_templates.{folder.name}"
    module_spec = importlib.util.spec_from_file_location(mod_name, module_path)
    if module_spec is None or module_spec.loader is None:
        raise ImportError(f"cannot import {module_path}")
    module = importlib.util.module_from_spec(module_spec)
    sys.modules[mod_name] = module  # so dataclasses/pickling inside templates work
    module_spec.loader.exec_module(module)
    cls = getattr(module, "Template", None)
    if cls is None or not issubclass(cls, DeviceTemplate):
        raise TypeError(f"{module_path} must define `class Template(DeviceTemplate)`")
    return cls(folder, spec)


@lru_cache(maxsize=None)
def list_templates() -> dict[str, DeviceTemplate]:
    out: dict[str, DeviceTemplate] = {}
    for folder in sorted(templates_dir().iterdir()):
        if folder.name.startswith(("_", ".")) or not (folder / "template.yaml").exists():
            continue
        tpl = _load_template(folder)
        out[tpl.name] = tpl
    return out


def get_template(name: str) -> DeviceTemplate:
    templates = list_templates()
    if name not in templates:
        raise KeyError(f"unknown template '{name}'. Available: {sorted(templates)}")
    return templates[name]
