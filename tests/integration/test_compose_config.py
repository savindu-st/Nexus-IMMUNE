from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.compose

ROOT = Path(__file__).parents[2]


def test_compose_config_is_valid() -> None:
    if shutil.which("docker") is None:
        pytest.skip("docker CLI is not installed")
    result = subprocess.run(
        # maintenance is intentionally behind the ops profile; enable it so the test sees
        # the full base service set.
        ["docker", "compose", "--profile", "ops", "config"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    config = yaml.safe_load(result.stdout)
    services = config["services"]
    assert set(services) == {
        "postgres",
        "migrate",
        "seed",
        "api",
        "worker",
        "control-writer",
        "simulator",
        "maintenance",
        "ui",
    }
    for name in ("api", "ui", "postgres"):
        ports = services[name].get("ports", [])
        assert ports, name
        for port in ports:
            assert str(port["host_ip"]) == "127.0.0.1", (name, port)
    for name in ("worker", "control-writer", "simulator", "maintenance", "api"):
        assert "healthcheck" in services[name], name
