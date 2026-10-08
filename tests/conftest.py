"""Shared test fixtures: a freshly seeded database in a temporary folder."""

import sqlite3

import pytest

from agent import config
from data.seed import build_database


@pytest.fixture(scope="session")
def seeded_db_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("agent-db") / "store.db"
    build_database(path)
    return path


@pytest.fixture
def seeded_db(seeded_db_path, monkeypatch):
    """Point the agent at the temporary database for one test."""
    monkeypatch.setattr(config, "DB_PATH", seeded_db_path)
    return seeded_db_path


@pytest.fixture
def email_for(seeded_db_path):
    """email_for("JPB-...") -> the driver email on that booking."""
    def lookup(ref):
        with sqlite3.connect(seeded_db_path) as db:
            return db.execute("SELECT d.email FROM bookings b JOIN drivers d USING (driver_id) "
                              "WHERE b.booking_ref = ?", (ref,)).fetchone()[0]
    return lookup
