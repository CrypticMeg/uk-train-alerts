"""Coordinate departure checks and notifications."""
import logging
from datetime import time
from typing import Optional, Protocol

from train_alerts.alert_rules import AlertRules

logger = logging.getLogger(__name__)


class DepartureStatus(Protocol):
    """Provide the departure time for a journey."""

    def get_odt(self, journey_id: str) -> time:
        """Return the origin departure time."""
        ...

    def get_actual_departure(self, journey_id: str) -> Optional[time]:
        """Return the actual departure time or None if not departed."""
        ...


class DepartureNotifier(Protocol):
    """Deliver departure notifications."""

    def send_departure(
        self, journey_id: str, departure_minutes_late: int
    ) -> bool:
        """Deliver a departure notification.

        For on-time (band 0), pass None.
        For not-yet-departed (band -1), pass -1.
        For late, pass the minutes late.
        """
        ...


class DepartureState(Protocol):
    """Store the last successfully notified departure band."""

    def get_departure_band(self, journey_id: str) -> Optional[int]:
        """Return the last notified band, or None before any notification."""
        ...

    def record_departure_band(self, journey_id: str, band: int) -> None:
        """Record a successfully notified departure band."""
        ...


class DepartureOrchestrator:
    """Coordinate departure checks using injected external components."""

    def __init__(
        self,
        train_status: DepartureStatus,
        alert_rules: AlertRules,
        notifier: DepartureNotifier,
        state: DepartureState,
    ) -> None:
        """Store the components needed for a departure check."""
        self._train_status = train_status
        self._alert_rules = alert_rules
        self._notifier = notifier
        self._state = state

    def check_departure(
        self, journey_id: str, current_time: time
    ) -> None:
        """Notify of a departure-band change and record successful delivery."""
        odt = self._train_status.get_odt(journey_id)
        actual_departure = self._train_status.get_actual_departure(
            journey_id
        )
        previous_band = self._state.get_departure_band(journey_id)

        if not self._alert_rules.should_notify_departure(
            previous_band, odt, actual_departure, current_time
        ):
            return

        band = self._alert_rules.departure_band(odt, actual_departure)
        if self._notifier.send_departure(journey_id, band):
            self._state.record_departure_band(journey_id, band)
        else:
            logger.warning(
                "Departure notification not delivered for %s", journey_id
            )
