from __future__ import annotations

import pytest

from immune.application.pseudonym import (
    derive_run_secret,
    hmac_ref,
    new_base_secret,
)
from immune.domain.ids import HMAC_REF_PATTERN

pytestmark = pytest.mark.unit


def test_hmac_ref_is_deterministic_and_opaque() -> None:
    secret = b"x" * 32
    first = hmac_ref(secret, "task-123")
    second = hmac_ref(secret, "task-123")
    other = hmac_ref(secret, "task-124")
    assert first == second
    assert first != other
    assert first.startswith("hmac-sha256:")
    assert len(first) == len("hmac-sha256:") + 64
    import re

    assert re.fullmatch(HMAC_REF_PATTERN, first)


def test_run_secret_is_per_run() -> None:
    base = new_base_secret()
    first = derive_run_secret(base, "run-1")
    second = derive_run_secret(base, "run-2")
    assert first != second
    assert first == derive_run_secret(base, "run-1")


def test_hmac_rejects_short_secret() -> None:
    with pytest.raises(ValueError):
        hmac_ref(b"short", "value")
    with pytest.raises(ValueError):
        hmac_ref(b"x" * 32, "")
