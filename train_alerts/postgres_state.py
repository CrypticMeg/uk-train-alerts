"""Persist journey monitoring state in PostgreSQL."""
from typing import Optional, Protocol


class StateCursor(Protocol):
    """Provide one row from a state query."""

    def fetchone(self) -> Optional[tuple]:
        """Return the next row, or None when no row exists."""
        ...


class StateConnection(Protocol):
    """Provide the database operations used by the state store."""

    def execute(
        self, query: str, params: tuple = ()
    ) -> StateCursor:
        """Execute a parameterised SQL statement."""
        ...

    def commit(self) -> None:
        """Commit a state change."""
        ...


class PostgresState:
    """Store independently notified state for each dated journey."""

    def __init__(self, connection: StateConnection) -> None:
        """Create the state table using the supplied connection."""
        self._connection = connection
        self._connection.execute(
            """CREATE TABLE IF NOT EXISTS uk_train_alerts.journey_state (
                journey_id TEXT PRIMARY KEY,
                departure_band INTEGER,
                delay_band INTEGER,
                cancellation_notified BOOLEAN NOT NULL DEFAULT FALSE,
                monitoring_stopped BOOLEAN NOT NULL DEFAULT FALSE
            )"""
        )
        self._connection.execute(
            """CREATE TABLE IF NOT EXISTS uk_train_alerts.application_state (
                name TEXT PRIMARY KEY,
                outage_notified BOOLEAN NOT NULL DEFAULT FALSE
            )"""
        )
        self._connection.commit()

    def _read(self, journey_id: str) -> Optional[tuple]:
        """Read a journey's stored values, if any."""
        return self._connection.execute(
            """SELECT departure_band, delay_band, cancellation_notified,
                      monitoring_stopped
               FROM uk_train_alerts.journey_state WHERE journey_id = %s""",
            (journey_id,),
        ).fetchone()

    def _write(self, journey_id: str, column: str, value: object) -> None:
        """Commit one state value without changing the others."""
        if column not in (
            "departure_band", "delay_band", "cancellation_notified",
            "monitoring_stopped",
        ):
            raise ValueError("invalid state column")
        self._connection.execute(
            f"""INSERT INTO uk_train_alerts.journey_state
                (journey_id, {column})
                VALUES (%s, %s)
                ON CONFLICT (journey_id)
                DO UPDATE SET {column} = EXCLUDED.{column}""",
            (journey_id, value),
        )
        self._connection.commit()

    def get_departure_band(self, journey_id: str) -> Optional[int]:
        """Return the last delivered departure band."""
        row = self._read(journey_id)
        return row[0] if row else None

    def record_departure_band(self, journey_id: str, band: int) -> None:
        """Record a delivered departure band."""
        self._write(journey_id, "departure_band", band)

    def get_delay_band(self, journey_id: str) -> Optional[int]:
        """Return the last delivered delay band."""
        row = self._read(journey_id)
        return row[1] if row else None

    def record_delay_band(self, journey_id: str, band: int) -> None:
        """Record a delivered delay band."""
        self._write(journey_id, "delay_band", band)

    def get_cancellation_notified(self, journey_id: str) -> bool:
        """Return whether cancellation was delivered."""
        row = self._read(journey_id)
        return bool(row and row[2])

    def record_cancellation_notified(self, journey_id: str) -> None:
        """Record a delivered cancellation."""
        self._write(journey_id, "cancellation_notified", True)

    def get_data_outage_notified(self, journey_id: str) -> bool:
        """Return whether the shared data outage was reported."""
        row = self._connection.execute(
            """SELECT outage_notified FROM uk_train_alerts.application_state
               WHERE name = %s""",
            ("rtt",),
        ).fetchone()
        return bool(row and row[0])

    def _record_outage(self, notified: bool) -> None:
        """Commit the shared RTT outage notification state."""
        self._connection.execute(
            """INSERT INTO uk_train_alerts.application_state
               (name, outage_notified)
               VALUES (%s, %s)
               ON CONFLICT (name)
               DO UPDATE SET outage_notified = EXCLUDED.outage_notified""",
            ("rtt", notified),
        )
        self._connection.commit()

    def record_data_outage_notified(self, journey_id: str) -> None:
        """Record a delivered shared data outage notification."""
        self._record_outage(True)

    def clear_data_outage_notified(self, journey_id: str) -> None:
        """Clear the outage notification state after recovery."""
        self._record_outage(False)

    def is_monitoring_stopped(self, journey_id: str) -> bool:
        """Return whether monitoring has stopped."""
        row = self._read(journey_id)
        return bool(row and row[3])

    def record_monitoring_stopped(self, journey_id: str) -> None:
        """Record that the journey is no longer monitored."""
        self._write(journey_id, "monitoring_stopped", True)
