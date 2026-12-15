"""Domain exceptions. Each maps to one HTTP status and a stable error code.

Messages are written for end users: they never contain filesystem paths, stack
traces, tokens or internal hostnames.
"""

from __future__ import annotations


class CompactAIError(Exception):
    status_code: int = 500
    code: str = "internal_error"

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class InvalidInputError(CompactAIError):
    status_code = 422
    code = "invalid_input"


class UnsafePathError(CompactAIError):
    status_code = 400
    code = "unsafe_path"


class NotFoundError(CompactAIError):
    status_code = 404
    code = "not_found"


class RunNotFoundError(NotFoundError):
    code = "run_not_found"


class ArtifactNotFoundError(NotFoundError):
    code = "artifact_not_found"


class ArtifactForbiddenError(CompactAIError):
    status_code = 403
    code = "artifact_forbidden"


class ArtifactTooLargeError(CompactAIError):
    status_code = 413
    code = "artifact_too_large"


class CorruptArtifactError(CompactAIError):
    """An artifact exists but cannot be parsed (corrupt, or still being written)."""

    status_code = 422
    code = "artifact_unreadable"


class ConflictError(CompactAIError):
    status_code = 409
    code = "conflict"


class AuthenticationError(CompactAIError):
    status_code = 401
    code = "unauthorized"


class PermissionDeniedError(CompactAIError):
    status_code = 403
    code = "forbidden"


class DependencyUnavailableError(CompactAIError):
    status_code = 503
    code = "dependency_unavailable"


class AgentUnavailableError(DependencyUnavailableError):
    code = "agent_unavailable"
    DEFAULT_MESSAGE = "Agent unavailable — live integration is not currently connected."

    def __init__(self, message: str | None = None, *, details: dict | None = None) -> None:
        super().__init__(message or self.DEFAULT_MESSAGE, details=details)


class AgentTimeoutError(CompactAIError):
    status_code = 504
    code = "agent_timeout"


class AgentProtocolError(CompactAIError):
    """The agent replied, but with a payload that does not satisfy the contract."""

    status_code = 502
    code = "agent_bad_response"


class GatewayUnavailableError(DependencyUnavailableError):
    code = "gateway_unavailable"
    DEFAULT_MESSAGE = "Job Gateway unavailable — job status and cancellation are not connected."

    def __init__(self, message: str | None = None, *, details: dict | None = None) -> None:
        super().__init__(message or self.DEFAULT_MESSAGE, details=details)


class GatewayRejectedError(CompactAIError):
    """The approved gateway refused an operation (budget, limits, ownership)."""

    status_code = 409
    code = "gateway_rejected"


class RequestTooLargeError(CompactAIError):
    status_code = 413
    code = "request_too_large"
