"""API settings from the environment. Infrastructure only; domain code never reads env."""

from __future__ import annotations

import os
from dataclasses import dataclass

API_VERSION = "0.1.0"


@dataclass(frozen=True, slots=True)
class Settings:
    env: str = "dev"
    auth_mode: str = "demo"
    database_url: str | None = None
    log_level: str = "INFO"
    service_name: str = "immune-api"

    @classmethod
    def from_env(cls) -> Settings:
        auth_mode = os.getenv("IMMUNE_AUTH_MODE", "demo").lower()
        if auth_mode not in {"demo", "oidc"}:
            raise ValueError("IMMUNE_AUTH_MODE must be 'demo' or 'oidc'")
        return cls(
            env=os.getenv("IMMUNE_ENV", "dev"),
            auth_mode=auth_mode,
            database_url=os.getenv("IMMUNE_DATABASE_URL") or None,
            log_level=os.getenv("IMMUNE_LOG_LEVEL", "INFO").upper(),
            service_name=os.getenv("IMMUNE_SERVICE_NAME", "immune-api"),
        )
