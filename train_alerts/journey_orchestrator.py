"""Coordinate cancellation and monitoring checks for a journey."""
from datetime import time
from typing import Protocol


class CancellationCheck(Protocol):
    """Check cancellation before other journey notifications."""

    def check_cancellation(self, journey_id: str) -> bool:
        """Return whether the journey should continue to be monitored."""
        ...


class JourneyCheck(Protocol):
    """Check departure and delay notifications for a journey."""

    def check_journey(self, journey_id: str, current_time: time) -> bool:
        """Return whether the journey should continue to be monitored."""
        ...


class JourneyOrchestrator:
    """Coordinate cancellation and departure/delay monitoring."""

    def __init__(
        self,
        cancellation: CancellationCheck,
        monitoring: JourneyCheck,
    ) -> None:
        """Store the cancellation and monitoring checks."""
        self._cancellation = cancellation
        self._monitoring = monitoring

    def check_journey(self, journey_id: str, current_time: time) -> bool:
        """Handle cancellation before checking departure or delay."""
        if not self._cancellation.check_cancellation(journey_id):
            return False
        return self._monitoring.check_journey(journey_id, current_time)
