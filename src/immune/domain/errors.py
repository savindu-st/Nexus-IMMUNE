"""Domain errors.

Errors in this module are pure: they carry a stable machine code and an optional
safe context mapping. They never embed raw payloads, free text or PII.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class DomainError(Exception):
    """Base class for expected domain failures."""

    code: str = "DOMAIN_ERROR"
    http_status: int = 400

    def __init__(self, message: str, **context: Any) -> None:
        super().__init__(message)
        self.message = message
        self.context: Mapping[str, Any] = context


class ContractViolation(DomainError):
    """An event or record violates the published contract."""

    code = "CONTRACT_VIOLATION"
    http_status = 422


class IdempotencyConflict(ContractViolation):
    """A changed event reused an existing ``(run_id, source_id, source_seq)``."""

    code = "EVENT_SEQUENCE_CONFLICT"
    http_status = 422


class CorrectionTargetNotFound(ContractViolation):
    """``supersedes_event_id`` does not resolve inside the run."""

    code = "SUPERSEDES_TARGET_NOT_FOUND"
    http_status = 422


class ControlCorrectionRejected(ContractViolation):
    """A correction cannot target a control event; reconciliation is required instead."""

    code = "CONTROL_CORRECTION_REJECTED"
    http_status = 422


class UnsupportedSchemaVersion(ContractViolation):
    """The event carries a schema version outside the N-1 support window."""

    code = "UNSUPPORTED_SCHEMA_VERSION"
    http_status = 422


class AggregateVersionConflict(DomainError):
    """A command carried an expected version that no longer matches."""

    code = "AGGREGATE_VERSION_CONFLICT"
    http_status = 409


class AggregateNotFound(DomainError):
    """The requested aggregate does not exist."""

    code = "AGGREGATE_NOT_FOUND"
    http_status = 404


class CaseNotFound(DomainError):
    """The requested case does not exist."""

    code = "CASE_NOT_FOUND"
    http_status = 404


class CaseKeyConflict(DomainError):
    """A second case reused a stable case key; one episode is one case."""

    code = "CASE_KEY_CONFLICT"
    http_status = 409


class EvidenceConflict(DomainError):
    """An immutable evidence version already exists for this case."""

    code = "EVIDENCE_VERSION_CONFLICT"
    http_status = 409


class EvidenceNotFound(DomainError):
    """The requested evidence does not exist."""

    code = "EVIDENCE_NOT_FOUND"
    http_status = 404


class ArtifactNotFound(DomainError):
    """No artifact with the requested digest exists."""

    code = "ARTIFACT_NOT_FOUND"
    http_status = 404


class ApprovalPolicyError(DomainError):
    """An approval request violates separation of duties or the role matrix."""

    code = "APPROVAL_POLICY_VIOLATION"
    http_status = 403


class ApprovalExpired(DomainError):
    """The approval expired before it was reserved."""

    code = "APPROVAL_EXPIRED"
    http_status = 409


class ApprovalAlreadyUsed(DomainError):
    """The approval was already reserved or consumed."""

    code = "APPROVAL_ALREADY_CONSUMED"
    http_status = 409


class MissingSecretError(DomainError):
    """A required secret is absent; the process must fail closed."""

    code = "SECRET_MISSING"
    http_status = 503


class AuthenticationError(DomainError):
    """The caller could not be authenticated."""

    code = "AUTH_INVALID"
    http_status = 401
