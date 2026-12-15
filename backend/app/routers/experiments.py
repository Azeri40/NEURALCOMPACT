"""Structured ExperimentConfig workflow (official LLM-fallback path, PDF §19).

* ``/experiments/validate`` gives validation feedback. With Ruslan's validator
  available it returns his short-lived ``validation_token``; with only the
  compat schema it returns no token.
* ``/experiments/submit`` forwards to the approved Job Gateway, and only with an
  explicit ``confirm_gpu_submission: true`` from the user.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..adapters.contracts import validate_config
from ..dependencies import Container, get_container, get_requester
from ..exceptions import GatewayUnavailableError, InvalidInputError
from ..schemas import (
    ExperimentSubmitRequest,
    ExperimentSubmitResponse,
    ExperimentValidateRequest,
    ExperimentValidateResponse,
)

router = APIRouter(tags=["experiments"])


@router.post("/experiments/validate", response_model=ExperimentValidateResponse, summary="Validate an ExperimentConfig")
def validate(body: ExperimentValidateRequest, container: Container = Depends(get_container)) -> ExperimentValidateResponse:
    valid, errors, normalized, source = validate_config(body.config)
    token = None
    if valid and container.gateway.is_available():
        result = container.gateway.validate(normalized or {})
        if result is not None:
            valid = bool(result.get("valid", False))
            errors = [str(e) for e in result.get("errors", [])][:20]
            normalized = result.get("normalized_config", normalized)
            token = result.get("validation_token") if valid else None
    return ExperimentValidateResponse(
        valid=valid, errors=errors, normalized_config=normalized, validation_token=token, schema_source=source
    )


@router.post("/experiments/submit", response_model=ExperimentSubmitResponse, summary="Submit a validated experiment")
def submit(
    body: ExperimentSubmitRequest,
    container: Container = Depends(get_container),
    requester: str = Depends(get_requester),
) -> ExperimentSubmitResponse:
    if not body.confirm_gpu_submission:
        raise InvalidInputError("GPU submission requires explicit confirmation (confirm_gpu_submission=true).")
    if not container.gateway.is_available():
        raise GatewayUnavailableError()
    record = container.gateway.submit(body.normalized_config, body.validation_token, requester)
    return ExperimentSubmitResponse(
        job_id=str(record["job_id"]),
        run_id=str(record["run_id"]) if record.get("run_id") else None,
        message="Submitted through the Job Gateway.",
    )
