"""Apply train notification rules."""
from datetime import time
from typing import Optional


class AlertRules:
    """Apply domain rules to train status changes."""

    def __init__(self, delay_band_size: int = 5) -> None:
        """Store the configured delay band size."""
        self._delay_band_size = delay_band_size

    def is_cancellation(
        self, cancelled: bool, alterations: tuple[str, ...]
    ) -> bool:
        """Return whether the train is cancelled or altered."""
        return cancelled or bool(alterations)

    def should_notify_cancellation(
        self, previously_notified: bool
    ) -> bool:
        """Return whether a cancellation has not already been notified."""
        return not previously_notified

    def delay_band(self, delay_minutes: int) -> int:
        """Return the delay band, treating early trains as on time."""
        return max(0, delay_minutes // self._delay_band_size)

    def should_notify_delay(
        self,
        previous_band: Optional[int],
        current_delay_minutes: int,
    ) -> bool:
        """Return whether the delay moved to a different band."""
        if previous_band is None:
            previous_band = 0

        return self.delay_band(current_delay_minutes) != previous_band

    def departure_band(
        self,
        odt: time,
        actual_departure: Optional[time],
    ) -> int:
        """Return the departure band.

        Band 0: departed on time or early.
        Band -1: not yet departed.
        Band N > 0: N minutes late.
        """
        if actual_departure is None:
            return -1

        odt_minutes = odt.hour * 60 + odt.minute
        departure_minutes = (
            actual_departure.hour * 60 + actual_departure.minute
        )
        late_minutes = departure_minutes - odt_minutes

        return max(0, late_minutes)

    def should_notify_departure(
        self,
        previous_band: Optional[int],
        odt: time,
        actual_departure: Optional[time],
        current_time: Optional[time] = None,
    ) -> bool:
        """Return whether to notify about departure status.

        Do not notify before the ODT. Notify on status changes.
        """
        if current_time is None:
            current_time = time.max

        if current_time < odt:
            return False

        current_band = self.departure_band(odt, actual_departure)

        if previous_band is None:
            return True

        return current_band != previous_band
