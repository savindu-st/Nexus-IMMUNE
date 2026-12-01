from __future__ import annotations

import os
from collections.abc import Iterator

import psycopg
import pytest


def _database_url() -> str:
    url = os.getenv("IMMUNE_TEST_DATABASE_URL") or os.getenv("IMMUNE_DATABASE_URL")
    if not url:
        pytest.skip("set IMMUNE_TEST_DATABASE_URL to a migrated PostgreSQL database for DB tests")
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


@pytest.fixture(scope="session")
def db_url() -> str:
    return _database_url()


@pytest.fixture
def db(db_url: str) -> Iterator[psycopg.Connection[tuple[object, ...]]]:
    with psycopg.connect(db_url, autocommit=True) as connection:
        yield connection
