"""Local RSA/JWKS fixture for OIDC tests. No network and no production key material."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa


class LocalIdp:
    def __init__(self, *, issuer: str = "https://idp.test", audience: str = "immune") -> None:
        self.issuer = issuer
        self.audience = audience
        self.kid = "test-key-1"
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = self.private_key.public_key().public_numbers()
        self.jwks = {
            "keys": [
                {
                    "kty": "RSA",
                    "kid": self.kid,
                    "use": "sig",
                    "alg": "RS256",
                    "n": _b64(public.n.to_bytes((public.n.bit_length() + 7) // 8, "big")),
                    "e": _b64(public.e.to_bytes((public.e.bit_length() + 7) // 8, "big")),
                }
            ]
        }

    def write_jwks(self, path: Path) -> Path:
        path.write_text(json.dumps(self.jwks), encoding="utf-8")
        return path

    def token(
        self,
        *,
        subject: str = "opaque-subject-1",
        roles: list[str] | None = None,
        issuer: str | None = None,
        audience: str | None = None,
        expires_in: int = 300,
        algorithm: str = "RS256",
        key: Any | None = None,
        kid: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> str:
        now = datetime.now(tz=UTC)
        claims: dict[str, Any] = {
            "iss": issuer or self.issuer,
            "aud": audience or self.audience,
            "sub": subject,
            "iat": now,
            "exp": now + timedelta(seconds=expires_in),
            "roles": roles if roles is not None else ["immune-viewer"],
        }
        if extra:
            claims.update(extra)
        headers = {"kid": kid if kid is not None else self.kid}
        return jwt.encode(
            claims,
            key or self.private_key,
            algorithm=algorithm,
            headers=headers,
        )


def _b64(value: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(value).decode().rstrip("=")


__all__ = ["LocalIdp"]
