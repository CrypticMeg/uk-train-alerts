"""Test persistent state without connecting to a database server."""
import sqlite3
from pathlib import Path
from unittest.mock import Mock

import pytest

from train_alerts.postgres_state import PostgresState


INITIAL_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "migrations" / "001_create_initial_structure.sql"
)


def test_initialization_does_not_modify_database_schema():
    """Leave schema management to the administrator."""
    connection = Mock()

    PostgresState(connection)

    connection.execute.assert_not_called()
    connection.commit.assert_not_called()


def test_initial_migration_creates_and_records_schema_version():
    """Create the state tables and record the applied migration."""
    connection = sqlite3.connect(":memory:")
    connection.execute("ATTACH DATABASE ':memory:' AS uk_train_alerts")

    connection.executescript(INITIAL_MIGRATION.read_text(encoding="utf-8"))

    assert connection.execute(
        "SELECT version FROM uk_train_alerts.schema_migrations"
    ).fetchall() == [(1,)]
    assert connection.execute(
        "SELECT * FROM uk_train_alerts.journey_state"
    ).fetchall() == []
    assert connection.execute(
        "SELECT * FROM uk_train_alerts.application_state"
    ).fetchall() == []
    connection.close()


def test_initial_migration_does_not_record_conflicting_existing_tables():
    """Roll back the migration if an existing state table conflicts."""
    connection = sqlite3.connect(":memory:")
    connection.execute("ATTACH DATABASE ':memory:' AS uk_train_alerts")
    connection.execute(
        "CREATE TABLE uk_train_alerts.journey_state (marker TEXT)"
    )
    connection.execute(
        "INSERT INTO uk_train_alerts.journey_state VALUES ('existing')"
    )
    connection.commit()

    with pytest.raises(sqlite3.OperationalError):
        connection.executescript(
            INITIAL_MIGRATION.read_text(encoding="utf-8")
        )
    connection.rollback()

    assert connection.execute(
        "SELECT marker FROM uk_train_alerts.journey_state"
    ).fetchall() == [("existing",)]
    assert connection.execute(
        """SELECT name FROM uk_train_alerts.sqlite_master
           WHERE name = 'schema_migrations'"""
    ).fetchall() == []
    connection.close()


def test_state_uses_dedicated_schema_not_default_schema(state_connection):
    """Keep state separate from tables with the same names in main."""
    connection = state_connection
    connection.execute(
        """CREATE TABLE journey_state (
            journey_id TEXT PRIMARY KEY, departure_band INTEGER,
            delay_band INTEGER, cancellation_notified BOOLEAN,
            monitoring_stopped BOOLEAN
        )"""
    )
    connection.execute(
        """CREATE TABLE application_state (
            name TEXT PRIMARY KEY, outage_notified BOOLEAN
        )"""
    )
    state = PostgresState(connection)
    state.record_departure_band("first", 3)
    state.record_data_outage_notified("first")

    assert connection.execute(
        "SELECT departure_band FROM uk_train_alerts.journey_state"
    ).fetchone() == (3,)
    assert connection.execute(
        "SELECT outage_notified FROM uk_train_alerts.application_state"
    ).fetchone() == (1,)
    assert connection.execute(
        "SELECT * FROM main.journey_state"
    ).fetchone() is None
    assert connection.execute(
        "SELECT * FROM main.application_state"
    ).fetchone() is None
    assert state.get_departure_band("first") == 3
    assert state.get_data_outage_notified("first")


def test_state_persists_per_journey_between_adapter_instances(
    state_connection,
):
    """Preserve delivered bands and stopped state without mixing journeys."""
    connection = state_connection
    state = PostgresState(connection)
    state.record_departure_band("first", -1)
    state.record_delay_band("first", 2)
    state.record_cancellation_notified("second")
    state.record_monitoring_stopped("second")

    restored = PostgresState(connection)

    assert restored.get_departure_band("first") == -1
    assert restored.get_delay_band("first") == 2
    assert not restored.get_cancellation_notified("first")
    assert restored.get_departure_band("second") is None
    assert restored.get_cancellation_notified("second")
    assert restored.is_monitoring_stopped("second")
    assert not restored.is_monitoring_stopped("first")


def test_outage_state_can_be_cleared_after_recovery(state_connection):
    """Persist outage notification state until recovery clears it."""
    connection = state_connection
    state = PostgresState(connection)
    assert not state.get_data_outage_notified("first")

    state.record_data_outage_notified("first")
    assert PostgresState(connection).get_data_outage_notified("first")
    assert PostgresState(connection).get_data_outage_notified("second")

    state.clear_data_outage_notified("second")
    assert not PostgresState(connection).get_data_outage_notified("first")
