"""Test persistent state without connecting to a database server."""
import sqlite3

from train_alerts.postgres_state import PostgresState


class LocalConnection:
    """Run compatible state SQL in an in-memory database for tests."""

    def __init__(self):
        """Create an isolated in-memory database."""
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute(
            "ATTACH DATABASE ':memory:' AS uk_train_alerts"
        )

    def execute(self, query, params=()):
        """Translate parameter placeholders and execute a statement."""
        return self.connection.execute(query.replace("%s", "?"), params)

    def commit(self):
        """Commit a state change."""
        self.connection.commit()


def test_state_uses_dedicated_schema_not_default_schema():
    """Keep state separate from tables with the same names in main."""
    connection = LocalConnection()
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


def test_state_persists_per_journey_between_adapter_instances():
    """Preserve delivered bands and stopped state without mixing journeys."""
    connection = LocalConnection()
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


def test_outage_state_can_be_cleared_after_recovery():
    """Persist outage notification state until recovery clears it."""
    connection = LocalConnection()
    state = PostgresState(connection)
    assert not state.get_data_outage_notified("first")

    state.record_data_outage_notified("first")
    assert PostgresState(connection).get_data_outage_notified("first")
    assert PostgresState(connection).get_data_outage_notified("second")

    state.clear_data_outage_notified("second")
    assert not PostgresState(connection).get_data_outage_notified("first")
