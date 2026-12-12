from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def test_start_reports_an_existing_server_on_the_port(tmp_path: Path) -> None:
    """A second cluster must not be started silently on an occupied port."""
    data = tmp_path / "pgdata"
    data.mkdir()
    (data / "PG_VERSION").write_text("16\n", encoding="utf-8")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_executable(
        bin_dir / "pg_ctl",
        """#!/usr/bin/env bash
for arg in "$@"; do [[ "$arg" == status ]] && exit 1; done
exit 0
""",
    )
    _write_executable(bin_dir / "pg_isready", "#!/usr/bin/env bash\nexit 0\n")

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["IMMUNE_PGDATA"] = str(data)
    env["IMMUNE_PGPORT"] = "55432"

    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "pg_local.sh"), "start"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "Port 55432 already has a PostgreSQL server" in result.stderr
    assert "IMMUNE_PGPORT" in result.stderr
