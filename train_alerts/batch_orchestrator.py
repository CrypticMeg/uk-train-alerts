"""Coordinate checks across configured journeys."""
from collections.abc import Iterable
from datetime import datetime, time
from typing import Protocol

from train_alerts.journey_orchestrator import JourneyCheck


class BatchStatus(Protocol):
    """Prepare train data before checking a journey."""

    def prepare(self, journey_id: str) -> None:
        """Fetch status for one journey."""
        ...

    def is_data_available(self) -> bool:
        """Return whether the prepared data source is available."""
        ...

    def is_train_found(self, journey_id: str) -> bool:
        """Return whether the prepared journey's train was found."""
        ...


class BatchState(Protocol):
    """Store completed monitoring decisions."""

    def is_monitoring_stopped(self, journey_id: str) -> bool:
        """Return whether the journey is no longer monitored."""
        ...

    def record_monitoring_stopped(self, journey_id: str) -> None:
        """Record that the journey is no longer monitored."""
        ...

    def clear_data_outage_notified(self, journey_id: str) -> None:
        """Clear the shared outage after all active checks recover."""
        ...


class BatchOrchestrator:
    """Check each active journey against freshly prepared data."""

    def __init__(
        self,
        status: BatchStatus,
        state: BatchState,
        journey: JourneyCheck,
        monitoring: JourneyCheck,
    ) -> None:
        """Store the status, state, and journey checks."""
        self._status = status
        self._state = state
        self._journey = journey
        self._monitoring = monitoring

    def check_journeys(
        self, journey_ids: Iterable[str], current_time: time | datetime
    ) -> None:
        """Check each journey that has not finished monitoring."""
        checked_id = None
        any_unavailable = False
        for journey_id in journey_ids:
            if self._state.is_monitoring_stopped(journey_id):
                continue
            checked_id = journey_id
            self._status.prepare(journey_id)
            available = self._status.is_data_available()
            if not available:
                any_unavailable = True
            if (
                not available
                or not self._status.is_train_found(journey_id)
            ):
                monitored = self._monitoring.check_journey(
                    journey_id, current_time
                )
            else:
                monitored = self._journey.check_journey(
                    journey_id, current_time
                )
            if not monitored:
                self._state.record_monitoring_stopped(journey_id)
        if checked_id is not None and not any_unavailable:
            self._state.clear_data_outage_notified(checked_id)
