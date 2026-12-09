"""Compatibility shim: the Phase 5 placeholder became the Phase 8 console.

New code imports :mod:`immune.ui.app`. This module keeps the historical imports used by
older tests and deployments working without duplicating page code.
"""

from __future__ import annotations

from immune.ui.app import (
    STYLE,
    Handler,
    QueryClient,
    main,
    render_audit,
    render_case,
    render_index,
    render_learning,
    render_plan,
    render_scenarios,
)

__all__ = [
    "STYLE",
    "Handler",
    "QueryClient",
    "main",
    "render_audit",
    "render_case",
    "render_index",
    "render_learning",
    "render_plan",
    "render_scenarios",
]
