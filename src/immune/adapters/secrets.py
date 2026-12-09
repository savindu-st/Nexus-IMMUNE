"""Secret providers (Phase 8, ADR-0033).

Only two backends are implemented: environment variables and mounted files. A managed secret
manager is documented as the production path, not implemented as a vendor client. Values are
returned to the caller and must never be logged or included in a problem detail.
"""

from __future__ import annotations

import os
from pathlib import Path
from threading import RLock

from immune.domain.errors import MissingSecretError


def _normalize(name: str) -> str:
    return name.strip().upper().replace("-", "_").replace(".", "_")


class EnvSecretProvider:
    """Read ``IMMUNE_<NAME>`` and, for Docker/Kubernetes mounts, ``IMMUNE_<NAME>_FILE``."""

    def __init__(self, environ: dict[str, str] | None = None) -> None:
        self._environ = dict(os.environ if environ is None else environ)

    def get(self, name: str) -> str | None:
        key = f"IMMUNE_{_normalize(name)}"
        file_key = f"{key}_FILE"
        file_path = self._environ.get(file_key)
        if file_path:
            return _read_secret_file(Path(file_path), name)
        value = self._environ.get(key)
        return value if value else None

    def require(self, name: str) -> str:
        value = self.get(name)
        if value is None:
            raise MissingSecretError(f"required secret is missing: {_normalize(name)}")
        return value


class FileSecretProvider:
    """Read ``<secret_dir>/<name>``; names are normalized to lower snake case."""

    def __init__(self, directory: Path) -> None:
        self._directory = Path(directory)
        self._lock = RLock()

    def _path(self, name: str) -> Path:
        normalized = _normalize(name).lower()
        if not normalized or "/" in normalized or ".." in normalized:
            raise ValueError("invalid secret name")
        return self._directory / normalized

    def get(self, name: str) -> str | None:
        path = self._path(name)
        with self._lock:
            if not path.is_file():
                return None
            return _read_secret_file(path, name)

    def require(self, name: str) -> str:
        value = self.get(name)
        if value is None:
            raise MissingSecretError(f"required secret is missing: {_normalize(name)}")
        return value


def _read_secret_file(path: Path, name: str) -> str:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise MissingSecretError(f"required secret is unreadable: {_normalize(name)}") from exc
    if not value:
        raise MissingSecretError(f"required secret is empty: {_normalize(name)}")
    return value


def provider_from_env() -> EnvSecretProvider | FileSecretProvider:
    backend = os.getenv("IMMUNE_SECRET_BACKEND", "env").lower()
    if backend == "env":
        return EnvSecretProvider()
    if backend == "file":
        directory = os.getenv("IMMUNE_SECRET_DIR", "/run/secrets")
        return FileSecretProvider(Path(directory))
    raise ValueError("IMMUNE_SECRET_BACKEND must be 'env' or 'file'")


__all__ = [
    "EnvSecretProvider",
    "FileSecretProvider",
    "provider_from_env",
]
