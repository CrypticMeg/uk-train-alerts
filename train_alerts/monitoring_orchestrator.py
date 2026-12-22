"""Coordinate all notifications due for one monitored journey."""
import logging
from datetime import datetime, time
from typing import Optional, Protocol

from train_alerts.alert_rules import AlertRules

logger = logging.getLogger(__name__)


class JourneyStatus(Protocol):
    """Provide the status used for departure and delay decisions."""

    def is_boarding_origin(self, journey_id: str) -> bool:
        """Return whether the boarding station is the train's origin."""
        ...

    def is_data_available(self) -> bool:
        """Return whether the train data source is available."""
        ...

    def is_train_found(self, journey_id: str) -> bool:
        """Return whether this journey's train exists in the data."""
        ...

    def has_departed_boarding_station(self, journey_id: str) -> bool:
        """Return whether the train has departed the boarding station."""
        ...

    def get_odt(self, journey_id: str) -> time | datetime:
        """Return the origin departure time."""
        ...

    def get_actual_departure(
        self, journey_id: str
    ) -> Optional[time | datetime]:
        """Return the actual departure time or None."""
        ...

    def get_delay_minutes(self, journey_id: str) -> Optional[int]:
        """Return the boarding-station delay, or None if unavailable."""
        ...


class JourneyNotifier(Protocol):
    """Deliver combined journey notifications."""

    def send_data_outage(self, journey_id: str) -> bool:
        """Deliver a train data outage notification."""
        ...

    def send_combined(
        self,
        journey_id: str,
        departure_minutes_late: Optional[int],
        delay_minutes: Optional[int],
    ) -> bool:
        """Deliver notifications, using delay zero for back on time."""
        ...


class JourneyState(Protocol):
    """Store the last successfully notified journey bands."""

    def get_data_outage_notified(self, journey_id: str) -> bool:
        """Return whether an outage notification was delivered."""
        ...

    def record_data_outage_notified(self, journey_id: str) -> None:
        """Record a successfully delivered outage notification."""
        ...

    def clear_data_outage_notified(self, journey_id: str) -> None:
        """Clear outage state after the train data source recovers."""
        ...

    def get_departure_band(self, journey_id: str) -> Optional[int]:
        """Return the last notified departure band."""
        ...

    def get_delay_band(self, journey_id: str) -> Optional[int]:
        """Return the last notified delay band."""
        ...

    def record_departure_band(self, journey_id: str, band: int) -> None:
        """Record a successfully notified departure band."""
        ...

    def record_delay_band(self, journey_id: str, band: int) -> None:
        """Record a successfully notified delay band."""
        ...


class MonitoringOrchestrator:
    """Coordinate combined departure and delay notifications."""

    def __init__(
        self,
        train_status: JourneyStatus,
        alert_rules: AlertRules,
        notifier: JourneyNotifier,
        state: JourneyState,
        manage_outage_recovery: bool = True,
    ) -> None:
        """Store the components needed for one journey check."""
        self._train_status = train_status
        self._alert_rules = alert_rules
        self._notifier = notifier
        self._state = state
        self._manage_outage_recovery = manage_outage_recovery

    def check_journey(
        self, journey_id: str, current_time: time | datetime
    ) -> bool:
        """Combine due notifications.

        Return whether monitoring continues.
        """
        if not self._train_status.is_data_available():
            if not self._state.get_data_outage_notified(journey_id):
                if self._notifier.send_data_outage(journey_id):
                    self._state.record_data_outage_notified(journey_id)
                else:
                    logger.warning(
                        "Data outage notification not delivered for %s",
                        journey_id,
                    )
            return True

        if self._manage_outage_recovery:
            self._state.clear_data_outage_notified(journey_id)
        if not self._train_status.is_train_found(journey_id):
            logger.error("Journey train not found: %s", journey_id)
            return True

        boarding_departed = (
            self._train_status.has_departed_boarding_station(journey_id)
        )
        if (
            boarding_departed
            and not self._train_status.is_boarding_origin(journey_id)
        ):
            return False

        odt = self._train_status.get_odt(journey_id)
        actual_departure = self._train_status.get_actual_departure(
            journey_id
        )
        previous_departure_band = self._state.get_departure_band(
            journey_id
        )
        departure_due = self._alert_rules.should_notify_departure(
            previous_departure_band,
            odt,
            actual_departure,
            current_time,
        )
        departure_band = None
        if departure_due:
            departure_band = self._alert_rules.departure_band(
                odt, actual_departure
            )

        delay = self._train_status.get_delay_minutes(journey_id)
        delay_due = False
        delay_band = None
        if delay is not None:
            previous_delay_band = self._state.get_delay_band(journey_id)
            delay_due = self._alert_rules.should_notify_delay(
                previous_delay_band, delay
            )
            if delay_due:
                delay_band = self._alert_rules.delay_band(delay)

        if not departure_due and not delay_due:
            if boarding_departed:
                return False
            return True

        departure_minutes = departure_band
        if departure_band == 0:
            departure_minutes = 0
        delay_minutes = None
        if delay_due:
            delay_minutes = delay if delay_band else 0

        if not self._notifier.send_combined(
            journey_id, departure_minutes, delay_minutes
        ):
            logger.warning(
                "Journey notification not delivered for %s", journey_id
            )
            return True

        if departure_due:
            self._state.record_departure_band(
                journey_id, departure_band
            )
        if delay_due:
            self._state.record_delay_band(journey_id, delay_band)
        if boarding_departed:
            return False
        return True
