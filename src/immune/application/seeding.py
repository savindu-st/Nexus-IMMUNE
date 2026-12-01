"""Seed control for deterministic runs (D5).

Python, NumPy and scikit-learn draw from process-global or NumPy generators; when those
libraries are installed they are seeded too. SimPy draws from Python's ``random`` module, so
the same seed covers it. The function is idempotent: seeding twice with the same value
resets the streams to the same state.
"""

from __future__ import annotations

import importlib
import random
from types import ModuleType


def seed_everything(seed: int) -> int:
    if seed < 0:
        raise ValueError("seed must be non-negative")
    random.seed(seed)
    numpy: ModuleType | None
    try:
        numpy = importlib.import_module("numpy")
    except ImportError:
        numpy = None
    if numpy is not None:
        numpy.random.seed(seed)
    # scikit-learn consumes NumPy's global RNG; no additional global seed is required.
    return seed
