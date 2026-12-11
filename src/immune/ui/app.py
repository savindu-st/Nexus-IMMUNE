"""IMMUNE React console entry point.

The deployed process is the BFF/static host in :mod:`immune.ui.server`; it serves the built
React bundle and proxies the allowlisted Query/demo API. Historical imports from
``immune.ui.app`` are kept for scripts and compatibility.
"""

from __future__ import annotations

from immune.ui.client import ApiError, ApiUnavailable, QueryClient
from immune.ui.contract import API_CALLS, SCHEMA_FIELDS
from immune.ui.server import Handler, main

__all__ = [
    "API_CALLS",
    "SCHEMA_FIELDS",
    "ApiError",
    "ApiUnavailable",
    "Handler",
    "QueryClient",
    "main",
]

if __name__ == "__main__":
    main()
