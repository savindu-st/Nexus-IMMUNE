from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "postgresql+psycopg://immune:secret@127.0.0.1:55432/immune_restore"


def _write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def _run_restore(
    tmp_path: Path, pg_restore_body: str
) -> tuple[subprocess.CompletedProcess[str], list[str], Path]:
    backup = tmp_path / "backup"
    backup.mkdir()
    dump = backup / "immune.dump"
    dump.write_bytes(b"custom-format-dump")
    sha = hashlib.sha256(dump.read_bytes()).hexdigest()
    (backup / "backup.json").write_text(
        json.dumps({"status": "pass", "sha256": sha, "format": "pg_dump-custom"}),
        encoding="utf-8",
    )

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    args_log = tmp_path / "pg_restore.args"
    _write_executable(bin_dir / "pg_restore", pg_restore_body.format(args_log=args_log))
    _write_executable(bin_dir / "uv", "#!/usr/bin/env bash\nexit 0\n")

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["IMMUNE_RESTORE_DATABASE_URL"] = TARGET
    env["IMMUNE_RUN_ID"] = ""
    env.pop("IMMUNE_MAINTENANCE_DATABASE_URL", None)
    env.pop("IMMUNE_EXPECTED_EVENTS", None)
    env.pop("IMMUNE_EXPECTED_STATE_HASH", None)

    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "pilot_restore.sh"), str(backup)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    args = args_log.read_text(encoding="utf-8").splitlines()
    return result, args, dump


def test_restore_passes_connection_url_via_dbname(tmp_path: Path) -> None:
    """Regression: the URL must be an option value, not pg_restore's positional dump name."""
    result, args, dump = _run_restore(
        tmp_path,
        '#!/usr/bin/env bash\nprintf \'%s\\n\' "$@" > "{args_log}"\n',
    )

    assert result.returncode == 0, result.stderr
    assert args[0] == "--dbname"
    assert args[1] == TARGET.replace("postgresql+psycopg:", "postgresql:", 1)
    assert "--clean" in args
    assert "--if-exists" in args
    assert args[-1] == str(dump)
    assert "backup SHA-256 verified" in result.stdout
    assert "restore verification passed" in result.stdout


def test_restore_tolerates_only_the_newer_client_timeout_header(tmp_path: Path) -> None:
    """A pg_dump 17+ header is the one error the drill may ignore; verification still runs."""
    result, _args, _dump = _run_restore(
        tmp_path,
        """#!/usr/bin/env bash
printf '%s\\n' "$@" > "{args_log}"
cat >&2 <<'EOF'
pg_restore: error: could not execute query: ERROR:  unrecognized """
        """configuration parameter "transaction_timeout"
Command was: SET transaction_timeout = 0;
pg_restore: warning: errors ignored on restore: 1
EOF
exit 1
""",
    )

    assert result.returncode == 0, result.stderr
    assert "ignored 1 transaction_timeout header error" in result.stderr
    assert "restore verification passed" in result.stdout


def test_restore_fails_on_any_other_pg_restore_error(tmp_path: Path) -> None:
    result, _args, _dump = _run_restore(
        tmp_path,
        """#!/usr/bin/env bash
printf '%s\\n' "$@" > "{args_log}"
echo 'pg_restore: error: could not execute query: ERROR: relation "events" does not exist' >&2
exit 1
""",
    )

    assert result.returncode != 0
    assert "restore failed" in result.stderr
    assert "restore verification passed" not in result.stdout
