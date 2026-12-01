"""Content-addressed local filesystem artifact store (demo profile).

The pilot will put an S3-compatible store behind the same ``ArtifactStore`` port. Digests
are ``sha256:<hex>``; writes are atomic via a temporary file and ``os.replace``.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from threading import RLock

from immune.application.ports import ArtifactRef
from immune.domain.errors import ArtifactNotFound


class LocalArtifactStore:
    def __init__(self, root: Path) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()

    @staticmethod
    def digest(data: bytes) -> str:
        return "sha256:" + hashlib.sha256(data).hexdigest()

    def _path(self, digest: str) -> Path:
        if not digest.startswith("sha256:") or len(digest) != 71:
            raise ArtifactNotFound("invalid artifact digest", digest=digest)
        return self._root / digest[7:9] / f"{digest[7:]}"

    def put(self, data: bytes, *, media_type: str = "application/octet-stream") -> ArtifactRef:
        digest = self.digest(data)
        path = self._path(digest)
        with self._lock:
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
                try:
                    with os.fdopen(fd, "wb") as handle:
                        handle.write(data)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(tmp_name, path)
                finally:
                    if os.path.exists(tmp_name):
                        os.unlink(tmp_name)
        return ArtifactRef(digest=digest, size=len(data), media_type=media_type)

    def get(self, digest: str) -> bytes:
        path = self._path(digest)
        try:
            data = path.read_bytes()
        except FileNotFoundError as exc:
            raise ArtifactNotFound("artifact not found", digest=digest) from exc
        if self.digest(data) != digest:
            raise ArtifactNotFound("artifact digest mismatch", digest=digest)
        return data

    def exists(self, digest: str) -> bool:
        return self._path(digest).is_file()
