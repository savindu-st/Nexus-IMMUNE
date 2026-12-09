"""Generic OIDC bearer verification and RBAC claim mapping (Phase 8, ADR-0033).

The verifier accepts only signed RS256/ES256 tokens from the configured issuer and audience.
There is no vendor-specific client. The local JWKS file is the offline/test path; the URL path
caches keys by ``kid`` and refreshes on an unknown key with a bounded refresh throttle.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jwt
import yaml
from jwt import PyJWK, PyJWKClient, PyJWKClientError

ALLOWED_ALGORITHMS = frozenset({"RS256", "ES256"})
DEFAULT_ROLE_MAP_PATH = Path("configs/policy/auth.v1.yaml")

READ_ROLES = frozenset({"viewer", "supervisor", "controller", "QA", "manager", "admin"})


class OidcVerificationError(Exception):
    """A token failed verification; the message is safe to return as problem detail."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class Principal:
    subject: str
    roles: frozenset[str]
    claims: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RoleMapping:
    role_claim: str
    roles: Mapping[str, frozenset[str]]
    policy_version: str

    @classmethod
    def from_path(cls, path: Path | None = None) -> RoleMapping:
        target = Path(path) if path is not None else DEFAULT_ROLE_MAP_PATH
        raw = yaml.safe_load(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or str(raw.get("version")) != "auth.v1":
            raise ValueError("unsupported auth policy version")
        roles_raw = raw.get("roles")
        if not isinstance(roles_raw, dict) or not roles_raw:
            raise ValueError("auth policy requires a roles mapping")
        roles: dict[str, frozenset[str]] = {}
        for role, claims in roles_raw.items():
            if not isinstance(claims, list) or not all(isinstance(item, str) for item in claims):
                raise ValueError("each role maps to a list of claim strings")
            roles[str(role)] = frozenset(str(item) for item in claims)
        return cls(
            role_claim=str(raw.get("role_claim", "roles")),
            roles=roles,
            policy_version=str(raw.get("policy_version", "policy.auth.v1")),
        )

    def map_claims(self, claims: Iterable[str]) -> frozenset[str]:
        values = set(claims)
        mapped: set[str] = set()
        for role, accepted in self.roles.items():
            if values & accepted:
                mapped.add("QA" if role == "qa" else role)
        return frozenset(mapped)


@dataclass(frozen=True, slots=True)
class OidcSettings:
    issuer: str
    audience: str
    jwks_url: str | None = None
    jwks_file: Path | None = None
    clock_skew_seconds: int = 30
    role_map: RoleMapping = field(default_factory=RoleMapping.from_path)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> OidcSettings:
        import os

        env = os.environ if environ is None else environ
        issuer = env.get("IMMUNE_OIDC_ISSUER", "").strip()
        audience = env.get("IMMUNE_OIDC_AUDIENCE", "").strip()
        jwks_url = env.get("IMMUNE_OIDC_JWKS_URL", "").strip() or None
        jwks_file_raw = env.get("IMMUNE_OIDC_JWKS_FILE", "").strip()
        if not issuer:
            raise ValueError("IMMUNE_OIDC_ISSUER is required in oidc mode")
        if not audience:
            raise ValueError("IMMUNE_OIDC_AUDIENCE is required in oidc mode")
        if not jwks_url and not jwks_file_raw:
            raise ValueError("IMMUNE_OIDC_JWKS_URL or IMMUNE_OIDC_JWKS_FILE is required")
        role_map_path = env.get("IMMUNE_OIDC_ROLE_MAP", "").strip()
        role_map = RoleMapping.from_path(Path(role_map_path) if role_map_path else None)
        role_claim = env.get("IMMUNE_OIDC_ROLE_CLAIM", "").strip()
        if role_claim and role_claim != role_map.role_claim:
            from dataclasses import replace

            role_map = replace(role_map, role_claim=role_claim)
        return cls(
            issuer=issuer,
            audience=audience,
            jwks_url=jwks_url,
            jwks_file=Path(jwks_file_raw) if jwks_file_raw else None,
            clock_skew_seconds=int(env.get("IMMUNE_OIDC_CLOCK_SKEW_SECONDS", "30")),
            role_map=role_map,
        )


class OidcVerifier:
    def __init__(self, settings: OidcSettings) -> None:
        self.settings = settings
        self._keys: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._last_refresh = 0.0
        self._refresh_seconds = 30.0
        self._client: PyJWKClient | None = None
        self._pending_token = ""
        if settings.jwks_file is not None:
            self._load_file(settings.jwks_file)
        else:
            assert settings.jwks_url is not None
            self._client = PyJWKClient(
                settings.jwks_url,
                cache_keys=False,
                timeout=5,
            )

    def _load_file(self, path: Path) -> None:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        keys = raw.get("keys") if isinstance(raw, dict) else None
        if not isinstance(keys, list):
            raise ValueError("JWKS file must contain a keys list")
        loaded: dict[str, Any] = {}
        for item in keys:
            if not isinstance(item, dict):
                continue
            kid = item.get("kid")
            if isinstance(kid, str):
                loaded[kid] = PyJWK(item).key
        if not loaded:
            raise ValueError("JWKS file contains no usable keys")
        self._keys = loaded
        self._last_refresh = time.monotonic()

    def _key_for(self, kid: str) -> Any:
        with self._lock:
            if kid in self._keys:
                return self._keys[kid]
            if self._client is None:
                raise OidcVerificationError("AUTH_INVALID", "Unknown signing key.")
            now = time.monotonic()
            if now - self._last_refresh < self._refresh_seconds:
                raise OidcVerificationError("AUTH_INVALID", "Unknown signing key.")
            self._last_refresh = now
            try:
                return self._client.get_signing_key_from_jwt(self._pending_token).key
            except PyJWKClientError as exc:
                raise OidcVerificationError(
                    "AUTH_INVALID", "Unable to refresh signing keys."
                ) from exc

    def verify(self, token: str) -> Principal:
        if not token:
            raise OidcVerificationError("AUTH_REQUIRED", "A bearer token is required.")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise OidcVerificationError("AUTH_INVALID", "The bearer token is malformed.") from exc
        algorithm = header.get("alg")
        if algorithm not in ALLOWED_ALGORITHMS:
            raise OidcVerificationError("AUTH_INVALID", "The token algorithm is not allowed.")
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise OidcVerificationError("AUTH_INVALID", "The token has no key identifier.")
        with self._lock:
            self._pending_token = token
        key = self._key_for(kid)
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=[algorithm],
                audience=self.settings.audience,
                issuer=self.settings.issuer,
                leeway=self.settings.clock_skew_seconds,
                options={
                    "require": ["exp", "iat", "iss", "aud", "sub"],
                    "verify_aud": True,
                    "verify_iss": True,
                    "verify_exp": True,
                    "verify_nbf": True,
                },
            )
        except jwt.ExpiredSignatureError as exc:
            raise OidcVerificationError("AUTH_INVALID", "The bearer token has expired.") from exc
        except jwt.InvalidAudienceError as exc:
            raise OidcVerificationError("AUTH_INVALID", "The token audience is wrong.") from exc
        except jwt.InvalidIssuerError as exc:
            raise OidcVerificationError("AUTH_INVALID", "The token issuer is wrong.") from exc
        except jwt.ImmatureSignatureError as exc:
            raise OidcVerificationError("AUTH_INVALID", "The token is not valid yet.") from exc
        except jwt.PyJWTError as exc:
            raise OidcVerificationError("AUTH_INVALID", "The bearer token is invalid.") from exc
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise OidcVerificationError("AUTH_INVALID", "The token subject is missing.")
        raw_roles = claims.get(self.settings.role_map.role_claim, [])
        if isinstance(raw_roles, str):
            role_values = [item for item in raw_roles.replace(",", " ").split() if item]
        elif isinstance(raw_roles, list):
            role_values = [str(item) for item in raw_roles if isinstance(item, str)]
        else:
            role_values = []
        roles = self.settings.role_map.map_claims(role_values)
        if not roles:
            raise OidcVerificationError("AUTH_INVALID", "No known role is assigned to this token.")
        return Principal(subject=subject, roles=roles, claims=claims)


__all__ = [
    "ALLOWED_ALGORITHMS",
    "READ_ROLES",
    "OidcSettings",
    "OidcVerificationError",
    "OidcVerifier",
    "Principal",
    "RoleMapping",
]
