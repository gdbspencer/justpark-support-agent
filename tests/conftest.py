"""Shared test fixtures: seeded databases in temporary folders, never data/store.db."""

import shutil
import sqlite3

import pytest

from agent import config, tracing
from data.seed import build_database


@pytest.fixture(autouse=True)
def never_send_traces(monkeypatch):
    """Tracing is off in every test, whatever is in .env. A test that wants to look at a
    trace sets up its own offline client (see test_tracing.py)."""
    monkeypatch.setenv("TRACING", "off")
    monkeypatch.setattr(tracing, "_client", None)
    monkeypatch.setattr(tracing, "_looked", False)
    monkeypatch.setattr(tracing, "_warned", False)


@pytest.fixture(autouse=True)
def never_the_real_database(tmp_path, monkeypatch):
    """By default, point the agent at a database that doesn't exist. A test that forgets
    to ask for one fails loudly instead of reading or changing data/store.db."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "no-database-here" / "store.db")


@pytest.fixture(scope="session")
def seeded_db_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("agent-db") / "store.db"
    build_database(path)
    return path


@pytest.fixture
def seeded_db(seeded_db_path, monkeypatch):
    """Point the agent at the shared seeded database. Read-only tests only."""
    monkeypatch.setattr(config, "DB_PATH", seeded_db_path)
    return seeded_db_path


@pytest.fixture
def fresh_db(seeded_db_path, tmp_path, monkeypatch):
    """A private copy of the seeded database for one test, so its writes can't affect any other."""
    path = tmp_path / "store.db"
    shutil.copy(seeded_db_path, path)
    monkeypatch.setattr(config, "DB_PATH", path)
    return path


@pytest.fixture
def email_for(seeded_db_path):
    """email_for("JPB-...") -> the driver email on that booking."""
    def lookup(ref):
        with sqlite3.connect(seeded_db_path) as db:
            return db.execute("SELECT d.email FROM bookings b JOIN drivers d USING (driver_id) "
                              "WHERE b.booking_ref = ?", (ref,)).fetchone()[0]
    return lookup
