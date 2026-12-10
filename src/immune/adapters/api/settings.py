"""API settings from the environment. Infrastructure only; domain code never reads env."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

API_VERSION = "0.1.0"


@dataclass(frozen=True, slots=True)
class Settings:
    env: str = "dev"
    auth_mode: str = "demo"
    database_url: str | None = None
    log_level: str = "INFO"
    service_name: str = "immune-api"
    learning_mode: str | None = None
    scenario_state_dir: Path = field(default_factory=lambda: Path("/tmp/immune"))
    scenario_dir: Path = field(default_factory=lambda: Path("configs/scenarios"))
    require_tls: bool = False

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
        if env == "pilot" and auth_mode != "oidc":
            raise ValueError("pilot deployments must use IMMUNE_AUTH_MODE=oidc")
        return cls(
            env=env,
            auth_mode=auth_mode,
            database_url=os.getenv("IMMUNE_DATABASE_URL") or None,
            log_level=os.getenv("IMMUNE_LOG_LEVEL", "INFO").upper(),
            service_name=os.getenv("IMMUNE_SERVICE_NAME", "immune-api"),
            learning_mode=learning_mode,
            scenario_state_dir=Path(os.getenv("IMMUNE_STATE_DIR", "/tmp/immune")),
            scenario_dir=Path(os.getenv("IMMUNE_SCENARIO_DIR", "configs/scenarios")),
            require_tls=env == "pilot",
        )
