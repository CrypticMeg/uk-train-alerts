"""Provide an isolated, migrated state database for unit tests."""
import sqlite3
from pathlib import Path

import pytest


class LocalConnection:
    """Run state SQL in an in-memory database."""

    def __init__(self):
        """Create an isolated database and apply the initial migration."""
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute(
            "ATTACH DATABASE ':memory:' AS uk_train_alerts"
        )
        migration = (
            Path(__file__).resolve().parents[2]
            / "migrations" / "001_create_initial_structure.sql"
        )
        self.connection.executescript(migration.read_text(encoding="utf-8"))

    def execute(self, query, params=()):
        """Translate parameter placeholders and execute a statement."""
        return self.connection.execute(query.replace("%s", "?"), params)

    def commit(self):
        """Commit a state change."""
        self.connection.commit()


@pytest.fixture
def state_connection():
    """Provide an isolated migrated state connection."""
    connection = LocalConnection()
    yield connection
    connection.connection.close()
