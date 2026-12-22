"""Coordinate cancellation checks and notifications."""
import logging
from enum import Enum, auto
from typing import Protocol

from train_alerts.alert_rules import AlertRules

logger = logging.getLogger(__name__)


class CancellationOutcome(Enum):
    """Describe what to do after a cancellation check."""

    CONTINUE = auto()
    STOP = auto()
    RETRY = auto()


class CancellationStatus(Protocol):
    """Provide cancellation and alteration status for a journey."""

    def get_cancellation_status(
        self, journey_id: str
    ) -> tuple[bool, tuple[str, ...]]:
        """Return whether cancelled and any service alterations."""
        ...


class CancellationNotifier(Protocol):
    """Deliver cancellation notifications."""

    def send_cancellation(
        self, journey_id: str, altered: bool
    ) -> bool:
        """Deliver a cancellation or alteration notification."""
        ...


class CancellationState(Protocol):
    """Store whether a cancellation notification was delivered."""

    def get_cancellation_notified(self, journey_id: str) -> bool:
        """Return whether the journey's cancellation was delivered."""
        ...

    def record_cancellation_notified(self, journey_id: str) -> None:
        """Record a successfully delivered cancellation notification."""
        ...


class CancellationOrchestrator:
    """Coordinate cancellation checks using injected external components."""

    def __init__(
        self,
        train_status: CancellationStatus,
        alert_rules: AlertRules,
        notifier: CancellationNotifier,
        state: CancellationState,
    ) -> None:
        """Store the components needed for a cancellation check."""
        self._train_status = train_status
        self._alert_rules = alert_rules
        self._notifier = notifier
        self._state = state

    def check_cancellation(self, journey_id: str) -> CancellationOutcome:
        """Notify of cancellation and return the monitoring outcome."""
        previously_notified = self._state.get_cancellation_notified(
            journey_id
        )
        if previously_notified:
            return CancellationOutcome.STOP

        cancelled, alterations = (
            self._train_status.get_cancellation_status(journey_id)
        )
        if not self._alert_rules.is_cancellation(cancelled, alterations):
            return CancellationOutcome.CONTINUE

        if not self._alert_rules.should_notify_cancellation(
            previously_notified
        ):
            return CancellationOutcome.STOP

        altered = not cancelled and bool(alterations)
        if self._notifier.send_cancellation(journey_id, altered):
            self._state.record_cancellation_notified(journey_id)
            return CancellationOutcome.STOP

        logger.warning(
            "Cancellation notification not delivered for %s", journey_id
        )
        return CancellationOutcome.RETRY
