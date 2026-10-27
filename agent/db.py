"""Tiny helpers for talking to data/store.db.

Every query takes its values separately from the SQL text (the `?` placeholders),
so a driver's input is only ever treated as data, never as SQL.
"""

import sqlite3
from contextlib import closing, contextmanager

from agent import config


def connect():
    """Open the database with named columns and foreign-key checks switched on."""
    # Read config.DB_PATH at call time, so tests can point it at a temporary database.
    connection = sqlite3.connect(config.DB_PATH)
    connection.row_factory = sqlite3.Row          # rows behave like dicts: row["status"]
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def fetch_one(sql, params=()):
    """Run a parameterised query and return the first row as a dict, or None."""
    with closing(connect()) as connection:     # closing() makes sure it's closed afterwards
        row = connection.execute(sql, params).fetchone()
    return dict(row) if row else None


def fetch_all(sql, params=()):
    """Run a parameterised query and return every row as a list of dicts."""
    with closing(connect()) as connection:
        return [dict(row) for row in connection.execute(sql, params).fetchall()]


@contextmanager
def transaction():
    """One connection for a check-then-write, saved all at once.

        with db.transaction() as connection:
            ...check something, then write...

    Commits when the block finishes; if anything goes wrong, nothing is saved.
    """
    with closing(connect()) as connection:
        # IMMEDIATE takes the write lock before we read anything, so a second
        # writer waits until we've committed, then sees our changes.
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
        except BaseException:
            connection.rollback()
            raise
        connection.commit()
