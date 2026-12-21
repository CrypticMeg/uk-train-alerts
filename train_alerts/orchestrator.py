"""Coordinate train checks and notifications."""
import logging
from typing import Optional, Protocol

from train_alerts.alert_rules import AlertRules

logger = logging.getLogger(__name__)


class TrainStatus(Protocol):
    """Provide the current boarding-station delay for a journey."""

    def get_delay_minutes(self, journey_id: str) -> int:
        """Return the delay in minutes."""
        ...


class DelayNotifier(Protocol):
    """Deliver delay notifications."""

    def send_delay(
        self, journey_id: str, delay_minutes: Optional[int]
    ) -> bool:
        """Deliver a delay or, for None, a back-on-time notification."""
        ...


class DelayState(Protocol):
    """Store the last successfully notified delay band."""

    def get_delay_band(self, journey_id: str) -> Optional[int]:
        """Return the last notified band, or None before any notification."""
        ...

    def record_delay_band(self, journey_id: str, band: int) -> None:
        """Record a successfully notified delay band."""
        ...


class Orchestrator:
    """Coordinate delay checks using injected external components."""

    def __init__(
        self,
        train_status: TrainStatus,
        alert_rules: AlertRules,
        notifier: DelayNotifier,
        state: DelayState,
    ) -> None:
        """Store the components needed for a delay check."""
        self._train_status = train_status
        self._alert_rules = alert_rules
        self._notifier = notifier
        self._state = state

    def check_delay(self, journey_id: str) -> None:
        """Notify of a delay-band change and record successful delivery."""
        delay = self._train_status.get_delay_minutes(journey_id)
        previous_band = self._state.get_delay_band(journey_id)
        if not self._alert_rules.should_notify_delay(previous_band, delay):
            return

        band = self._alert_rules.delay_band(delay)
        message_delay = delay if band else None
        if self._notifier.send_delay(journey_id, message_delay):
            self._state.record_delay_band(journey_id, band)
        else:
            logger.warning(
                "Delay notification not delivered for %s", journey_id
            )
