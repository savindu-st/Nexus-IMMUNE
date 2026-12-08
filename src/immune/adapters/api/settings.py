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
    learning_mode: str | None = None

    @classmethod
    def from_env(cls) -> Settings:
        auth_mode = os.getenv("IMMUNE_AUTH_MODE", "demo").lower()
        if auth_mode not in {"demo", "oidc"}:
            raise ValueError("IMMUNE_AUTH_MODE must be 'demo' or 'oidc'")
        env = os.getenv("IMMUNE_ENV", "dev")
        learning_mode = os.getenv("IMMUNE_LEARNING_MODE")
        if learning_mode is not None:
            learning_mode = learning_mode.lower()
            if learning_mode not in {"frozen", "learning"}:
                raise ValueError("IMMUNE_LEARNING_MODE must be 'frozen' or 'learning'")
            if env not in {"demo", "test"}:
                raise ValueError("IMMUNE_LEARNING_MODE is a demo/test override only")
        return cls(
            env=env,
            auth_mode=auth_mode,
            database_url=os.getenv("IMMUNE_DATABASE_URL") or None,
            log_level=os.getenv("IMMUNE_LOG_LEVEL", "INFO").upper(),
            service_name=os.getenv("IMMUNE_SERVICE_NAME", "immune-api"),
            learning_mode=learning_mode,
        )
