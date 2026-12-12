from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from immune.adapters.audit_sinks import FileAnchorSink, StdoutAnchorSink, sink_writer
from immune.domain.audit import AnchorRecord, AnchorSink

pytestmark = [pytest.mark.unit, pytest.mark.pilot]


def _record() -> AnchorRecord:
    return AnchorRecord(
        run_id="run-anchor-sink",
        anchor_seq=1,
        head_hash="a" * 64,
        anchored_at=datetime(2026, 12, 12, 12, 0, tzinfo=UTC),
        sink=AnchorSink.FILE,
    )


def test_file_sink_appends_one_canonical_line(tmp_path: Path) -> None:
    path = tmp_path / "anchors" / "audit.jsonl"
    sink = FileAnchorSink(path)
    first = sink.write(_record())
    second = sink.write(_record())
    assert first and first.startswith("file:")
    assert second and second.startswith("file:")
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    payload = json.loads(lines[0])
    assert payload["head_hash"] == "a" * 64
    assert payload["sink"] == "file"


def test_stdout_sink_writes_the_same_canonical_line(capsys: pytest.CaptureFixture[str]) -> None:
    assert StdoutAnchorSink().write(_record()) == "stdout"
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["run_id"] == "run-anchor-sink"


def test_sink_factory_refuses_missing_configuration(tmp_path: Path) -> None:
    assert isinstance(sink_writer("file", out=tmp_path / "a.jsonl"), FileAnchorSink)
    with pytest.raises(ValueError, match="requires --out"):
        sink_writer("file")
    with pytest.raises(ValueError, match="requires --webhook-url"):
        sink_writer("webhook")
    with pytest.raises(ValueError, match="unsupported"):
        sink_writer("unknown")
