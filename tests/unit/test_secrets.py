from __future__ import annotations

from pathlib import Path

import pytest

from immune.adapters.api.main import create_app
from immune.adapters.api.settings import Settings
from immune.adapters.clock.system import FixedClock
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.secrets import EnvSecretProvider, FileSecretProvider
from immune.domain.errors import MissingSecretError
from tests.fixtures.oidc import LocalIdp

pytestmark = pytest.mark.pilot


def test_env_provider_reads_values_and_files(tmp_path: Path) -> None:
    mounted = tmp_path / "token"
    mounted.write_text("from-file\n", encoding="utf-8")
    provider = EnvSecretProvider(
        {"IMMUNE_WMS_TOKEN": "from-env", "IMMUNE_OIDC_CLIENT_SECRET_FILE": str(mounted)}
    )
    assert provider.get("wms_token") == "from-env"
    assert provider.get("oidc_client_secret") == "from-file"
    assert provider.get("absent") is None
    with pytest.raises(MissingSecretError):
        provider.require("absent")


def test_file_provider_normalizes_and_fails_closed(tmp_path: Path) -> None:
    (tmp_path / "wms_token").write_text("file-token\n", encoding="utf-8")
    provider = FileSecretProvider(tmp_path)
    assert provider.require("WMS-TOKEN") == "file-token"
    with pytest.raises(MissingSecretError):
        provider.require("missing")
    (tmp_path / "empty").write_text("\n", encoding="utf-8")
    with pytest.raises(MissingSecretError):
        provider.require("empty")


def test_pilot_startup_fails_closed_without_a_required_secret(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("IMMUNE_DATABASE_URL", "postgresql+psycopg://example/immune")
    monkeypatch.setenv("IMMUNE_MAINTENANCE_DATABASE_URL", "postgresql+psycopg://example/immune")
    monkeypatch.setenv("IMMUNE_AUDIT_DATABASE_URL", "postgresql+psycopg://example/immune")
    monkeypatch.setenv("IMMUNE_OIDC_ISSUER", "https://idp.test")
    monkeypatch.setenv("IMMUNE_OIDC_AUDIENCE", "immune")
    monkeypatch.setenv("IMMUNE_WMS_BASE_URL", "https://wms.test")
    monkeypatch.setenv("IMMUNE_SECRET_BACKEND", "file")
    monkeypatch.setenv("IMMUNE_SECRET_DIR", str(tmp_path))
    verifier = _verifier(tmp_path)
    with pytest.raises(MissingSecretError):
        create_app(
            Settings(env="pilot", auth_mode="oidc", database_url=None),
            store=InMemoryEventLog(FixedClock()),
            oidc_verifier=verifier,
        )


def _verifier(tmp_path: Path):
    from immune.adapters.api.oidc import OidcSettings, OidcVerifier

    idp = LocalIdp()
    path = idp.write_jwks(tmp_path / "jwks.json")
    return OidcVerifier(OidcSettings(issuer=idp.issuer, audience=idp.audience, jwks_file=path))
