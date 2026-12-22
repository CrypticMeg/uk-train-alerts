"""Test persistent state without connecting to a database server."""
import sqlite3

from train_alerts.postgres_state import PostgresState


class LocalConnection:
    """Run compatible state SQL in an in-memory database for tests."""

    def __init__(self):
        """Create an isolated in-memory database."""
        self.connection = sqlite3.connect(":memory:")

    def execute(self, query, params=()):
        """Translate parameter placeholders and execute a statement."""
        return self.connection.execute(query.replace("%s", "?"), params)

    def commit(self):
        """Commit a state change."""
        self.connection.commit()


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
