"""Shared pytest fixtures. pytest finds this file automatically."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from main import app


@pytest.fixture
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the app to a fresh database file in pytest's temporary folder.

    monkeypatch undoes the change after each test, and every test gets its own
    tmp_path, so tests never see each other's data and never touch notes.db.
    """
    path = tmp_path / "test.db"
    monkeypatch.setenv("NOTES_DB_PATH", str(path))
    return path


@pytest.fixture
def client(db_path: Path) -> Iterator[TestClient]:
    """A test client for the app.

    Using `with` runs the app's lifespan, which creates the notes table.
    """
    with TestClient(app) as test_client:
        yield test_client
