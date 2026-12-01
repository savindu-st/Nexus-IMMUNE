from __future__ import annotations

import random

import pytest

from immune.application.seeding import seed_everything

pytestmark = pytest.mark.unit


def test_seed_resets_the_random_stream() -> None:
    seed_everything(42)
    first = [random.random() for _ in range(3)]
    seed_everything(42)
    second = [random.random() for _ in range(3)]
    assert first == second


def test_different_seeds_diverge() -> None:
    seed_everything(1)
    first = random.random()
    seed_everything(2)
    second = random.random()
    assert first != second


def test_negative_seed_is_rejected() -> None:
    with pytest.raises(ValueError):
        seed_everything(-1)
