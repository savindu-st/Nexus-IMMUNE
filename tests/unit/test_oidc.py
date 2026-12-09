from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from immune.adapters.api.main import create_app
from immune.adapters.api.oidc import OidcSettings, OidcVerificationError, OidcVerifier
from immune.adapters.api.settings import Settings
from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.event_log import InMemoryEventLog
from tests.fixtures.oidc import LocalIdp

pytestmark = pytest.mark.pilot


@pytest.fixture
def idp(tmp_path: Path) -> LocalIdp:
    return LocalIdp()


@pytest.fixture
def verifier(idp: LocalIdp, tmp_path: Path) -> OidcVerifier:
    path = idp.write_jwks(tmp_path / "jwks.json")
    return OidcVerifier(
        OidcSettings(
            issuer=idp.issuer,
            audience=idp.audience,
            jwks_file=path,
            clock_skew_seconds=0,
        )
    )


def test_valid_token_maps_known_roles(idp: LocalIdp, verifier: OidcVerifier) -> None:
    token = idp.token(roles=["immune-controller", "immune-manager", "immune-qa"])
    principal = verifier.verify(token)
    assert principal.subject == "opaque-subject-1"
    assert principal.roles == frozenset({"controller", "manager", "QA"})


@pytest.mark.parametrize(
    ("token_kwargs", "code"),
    [
        ({"expires_in": -10}, "AUTH_INVALID"),
        ({"issuer": "https://wrong.test"}, "AUTH_INVALID"),
        ({"audience": "wrong-audience"}, "AUTH_INVALID"),
        ({"roles": ["unknown-claim"]}, "AUTH_INVALID"),
        ({"algorithm": "HS256", "key": "shared-secret"}, "AUTH_INVALID"),
        ({"kid": "unknown-kid"}, "AUTH_INVALID"),
    ],
)
def test_negative_matrix(
    idp: LocalIdp, verifier: OidcVerifier, token_kwargs: dict, code: str
) -> None:
    token = idp.token(**token_kwargs)
    with pytest.raises(OidcVerificationError) as exc:
        verifier.verify(token)
    assert exc.value.code == code


def test_unsigned_and_hs256_tokens_are_rejected(idp: LocalIdp, verifier: OidcVerifier) -> None:
    from datetime import UTC, datetime

    import jwt

    now = datetime.now(tz=UTC)
    unsigned = jwt.encode(
        {
            "iss": idp.issuer,
            "aud": idp.audience,
            "sub": "unsigned",
            "iat": now,
            "exp": now,
            "roles": ["immune-viewer"],
        },
        None,
        algorithm="none",
        headers={"kid": idp.kid},
    )
    with pytest.raises(OidcVerificationError):
        verifier.verify(unsigned)
    hs = idp.token(algorithm="HS256", key="shared-secret")
    with pytest.raises(OidcVerificationError):
        verifier.verify(hs)


def test_missing_token_is_auth_required(verifier: OidcVerifier) -> None:
    with pytest.raises(OidcVerificationError) as exc:
        verifier.verify("")
    assert exc.value.code == "AUTH_REQUIRED"


def test_api_refuses_demo_headers_in_oidc_mode(
    idp: LocalIdp, verifier: OidcVerifier, tmp_path: Path
) -> None:
    app = create_app(
        Settings(env="test", auth_mode="oidc", database_url=None),
        store=InMemoryEventLog(FixedClock()),
        oidc_verifier=verifier,
    )
    with TestClient(app) as client:
        response = client.get("/v1/cases?run_id=run-a", headers={"X-Immune-Demo-Role": "viewer"})
        assert response.status_code == 401
        assert response.json()["code"] == "AUTH_INVALID"
        missing = client.get("/v1/cases?run_id=run-a")
        assert missing.status_code == 401
        assert missing.json()["code"] == "AUTH_REQUIRED"
        token = idp.token(roles=["immune-viewer"])
        allowed = client.get("/v1/cases?run_id=run-a", headers={"Authorization": f"Bearer {token}"})
        assert allowed.status_code == 200
        assert allowed.json()["items"] == []


def test_oidc_mode_requires_complete_settings(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="IMMUNE_OIDC_ISSUER"):
        OidcSettings.from_env({})
    with pytest.raises(ValueError, match="IMMUNE_OIDC_AUDIENCE"):
        OidcSettings.from_env({"IMMUNE_OIDC_ISSUER": "https://idp.test"})
    with pytest.raises(ValueError, match="JWKS"):
        OidcSettings.from_env(
            {
                "IMMUNE_OIDC_ISSUER": "https://idp.test",
                "IMMUNE_OIDC_AUDIENCE": "immune",
            }
        )
