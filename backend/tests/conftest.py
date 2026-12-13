"""测试基座：真实 PostgreSQL 16 + 独立 schema，逐条用例前清表。"""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

if not os.environ.get("DATABASE_URL"):
    raise RuntimeError("测试需要设置 DATABASE_URL，例如 postgresql+psycopg://user:pass@host:5432/dbname")

# pytest-xdist 并行时每个 worker 用独立 schema，避免互相 TRUNCATE
_worker = os.environ.get("PYTEST_XDIST_WORKER", "")
if _worker:
    os.environ["DB_SCHEMA"] = f"evt4570_{_worker}"
os.environ.setdefault("DB_SCHEMA", "evt4570")

from app import models as m  # noqa: E402
from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def prepare_schema():
    with engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{m.SCHEMA}"'))
    m.Base.metadata.create_all(engine)
    yield


@pytest.fixture(autouse=True)
def clean_db():
    tables = ", ".join(f'{m.SCHEMA}."{table.name}"' for table in reversed(m.Base.metadata.sorted_tables))
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
