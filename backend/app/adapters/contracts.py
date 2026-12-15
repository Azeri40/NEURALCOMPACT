"""Access to shared team contracts, with temporary compatibility fallbacks.

* ``configs/schemas/experiment_config.py`` (Ruslan + Tural) – ExperimentConfig.
* ``evaluation/schemas.py`` (Polad + Tural) – metrics / physics report schemas.

When the shared module is importable it is always used. Otherwise the
``Compat*`` models below are used. They copy the example in PDF §8.0 verbatim,
are used **only for client-side validation feedback**, and never produce a
submission token: GPU submission always requires Ruslan's validator and Gateway.
Delete the compat classes once the shared modules are merged.
"""

from __future__ import annotations

import importlib
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class CompatSweepSpec(BaseModel):
    """TEMPORARY copy of PDF §8.0 SweepSpec. Owner of the real schema: Ruslan."""

    model_config = ConfigDict(extra="forbid")
    vgs: tuple[float, float, float] = (0.0, 0.8, 0.01)
    vds: tuple[float, float, float] = (0.0, 0.8, 0.02)
    temperature_c: list[float] = [25.0]

    @field_validator("vgs", "vds")
    @classmethod
    def _range(cls, v: tuple[float, float, float]) -> tuple[float, float, float]:
        if not (-1.5 <= v[0] < v[1] <= 1.5 and 0 < v[2] <= 0.1):
            raise ValueError("sweep must satisfy -1.5 <= start < stop <= 1.5 and 0 < step <= 0.1 [V]")
        return v


class CompatExperimentConfig(BaseModel):
    """TEMPORARY copy of PDF §8.0 ExperimentConfig. Owner of the real schema: Ruslan (+Tural)."""

    model_config = ConfigDict(extra="forbid")
    template: Literal["finfet_n", "finfet_p", "rram_quasistatic"]
    model: Literal["poly_ridge", "lgbm", "mlp", "pinn_soft", "pcnn_hard", "pcnn_sobolev"]
    sweep: CompatSweepSpec = Field(default_factory=CompatSweepSpec)
    geometry: dict[str, float] = {"L_nm": 21.0, "NFIN": 3}
    split: Literal["curve_holdout", "geometry_holdout"] = "curve_holdout"
    hidden: list[int] = [64, 64, 64]
    activation: Literal["tanh", "silu"] = "tanh"
    lr: float = Field(1e-3, gt=1e-6, lt=1e-1)
    epochs: int = Field(4000, le=20000)
    physics_weights: dict[str, float] = {}
    seed: int = 0
    max_gpu_minutes: int = Field(60, le=480)


def shared_experiment_config() -> type[BaseModel] | None:
    try:
        module = importlib.import_module("configs.schemas.experiment_config")
        model = module.ExperimentConfig
    except (ImportError, AttributeError):
        return None
    return model if isinstance(model, type) and issubclass(model, BaseModel) else None


def shared_evaluation_schemas_available() -> bool:
    try:
        importlib.import_module("evaluation.schemas")
    except ImportError:
        return False
    return True


def validate_config(config: dict[str, Any]) -> tuple[bool, list[str], dict[str, Any] | None, Literal["shared", "compat"]]:
    """Validate an ExperimentConfig payload. Returns (valid, errors, normalized, schema_source)."""
    shared = shared_experiment_config()
    model = shared or CompatExperimentConfig
    source: Literal["shared", "compat"] = "shared" if shared else "compat"
    try:
        instance = model.model_validate(config)
    except ValidationError as exc:
        errors = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()][:20]
        return False, errors, None, source
    return True, [], instance.model_dump(mode="json"), source
