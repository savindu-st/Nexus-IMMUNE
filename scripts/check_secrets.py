#!/usr/bin/env python3
"""Small, dependency-free secret scan for CI (H3/DB-06 evidence).

It is intentionally conservative: high-signal private key markers, cloud access keys, VCS
tokens, and credential-like assignments outside the documented local demo defaults. It does
not replace a dedicated scanner in a pilot, but it keeps obvious secrets out of Phase 0.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = {
    ".git",
    ".venv",
    "dist",
    "build",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
}
SKIP_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".parquet",
    ".pyc",
    ".gz",
    ".zip",
}
ALLOWLIST = {
    "postgresql://postgres@127.0.0.1:55432/immune_test",
    "postgresql+psycopg://postgres@127.0.0.1:55432/immune_test",
    "postgresql://immune:immune@localhost:5432/immune",
    "postgresql+psycopg://immune:immune@localhost:5432/immune",
    "local-demo-password-not-a-secret",
    "hmac-sha256:",
}

PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("openai-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    (
        "credential-assignment",
        re.compile(
            r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)\b\s*[:=]\s*['\"]([^'\"]{8,})['\"]"
        ),
    ),
]


def iter_files() -> list[Path]:
    files: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_PARTS for part in path.parts):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        files.append(path)
    return files


def scan() -> list[str]:
    findings: list[str] = []
    for path in iter_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            if any(allowed in line for allowed in ALLOWLIST):
                continue
            for name, pattern in PATTERNS:
                match = pattern.search(line)
                if not match:
                    continue
                if name == "credential-assignment" and match.group(1) in ALLOWLIST:
                    continue
                if name == "openai-key" and "sk-" in line and "risk" in line.lower():
                    continue
                findings.append(f"{path.relative_to(ROOT)}:{line_number}: {name}")
    return findings


def main() -> int:
    findings = scan()
    for finding in findings:
        print(finding)
    if findings:
        print(f"secret scan failed: {len(findings)} finding(s)", file=sys.stderr)
        return 1
    print("secret scan clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
