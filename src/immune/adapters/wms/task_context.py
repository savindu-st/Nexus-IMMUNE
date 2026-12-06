"""Task-context adapter for scanned-GTIN substitution detection.

The frozen v1 event contract carries an HMAC task reference, not the expected GTIN. A WMS
adapter supplies that mapping through the ``TaskContext`` protocol. This JSON-backed adapter
is the deployable Phase 4 implementation; the simulator can still run without one, in which
case the substitution rule is explicitly degraded.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from immune.domain.ids import GTIN_PATTERN

_TASK_ID = re.compile(r"^[A-Za-z0-9._:+-]{1,128}$")


@dataclass(frozen=True, slots=True)
class JsonTaskContext:
    """Immutable task-reference mapping keyed by ``(run_id, task_id)``."""

    tasks: Mapping[tuple[str, str], str]

    def __post_init__(self) -> None:
        cleaned: dict[tuple[str, str], str] = {}
        for (run_id, task_id), gtin in self.tasks.items():
            if not run_id or not _TASK_ID.fullmatch(str(task_id)):
                raise ValueError(f"invalid task context key: {run_id!r}/{task_id!r}")
            if not re.fullmatch(GTIN_PATTERN, str(gtin)):
                raise ValueError(f"invalid expected GTIN for task {task_id!r}")
            cleaned[(str(run_id), str(task_id))] = str(gtin)
        object.__setattr__(self, "tasks", dict(sorted(cleaned.items())))

    def expected_gtin(self, run_id: str, task_id: str) -> str | None:
        return self.tasks.get((run_id, task_id))

    @classmethod
    def from_path(cls, path: Path) -> JsonTaskContext:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_mapping(raw)

    @classmethod
    def from_mapping(cls, raw: object) -> JsonTaskContext:
        if not isinstance(raw, Mapping):
            raise ValueError("task context must be a JSON object")
        tasks: dict[tuple[str, str], str] = {}
        if "tasks" in raw:
            rows = raw["tasks"]
            if not isinstance(rows, list):
                raise ValueError("task context 'tasks' must be a list")
            for row in rows:
                if not isinstance(row, Mapping):
                    raise ValueError("each task context row must be an object")
                run_id = row.get("run_id")
                task_id = row.get("task_id")
                gtin = row.get("gtin")
                if (
                    not isinstance(run_id, str)
                    or not isinstance(task_id, str)
                    or not isinstance(gtin, str)
                ):
                    raise ValueError("task context rows require run_id, task_id and gtin strings")
                tasks[(run_id, task_id)] = gtin
        else:
            for run_id, value in raw.items():
                if not isinstance(value, Mapping):
                    raise ValueError("task context values must be objects keyed by task_id")
                for task_id, gtin in value.items():
                    if not isinstance(gtin, str):
                        raise ValueError("task context GTIN values must be strings")
                    tasks[(str(run_id), str(task_id))] = gtin
        return cls(tasks=tasks)


__all__ = ["JsonTaskContext"]
