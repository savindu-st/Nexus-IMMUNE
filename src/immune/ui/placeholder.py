"""Compatibility shim: the console moved to a React SPA served by the BFF.

New code imports :mod:`immune.ui.server` or :mod:`immune.ui.app`. This module keeps the
historical Handler/main imports working for deployments and scripts.
"""

from __future__ import annotations

from immune.ui.app import (
    API_CALLS,
    SCHEMA_FIELDS,
    ApiError,
    ApiUnavailable,
    Handler,
    QueryClient,
    main,
)

__all__ = [
    "API_CALLS",
    "SCHEMA_FIELDS",
    "ApiError",
    "ApiUnavailable",
    "Handler",
    "QueryClient",
    "main",
]
