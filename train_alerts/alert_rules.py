"""Apply train notification rules."""
from datetime import datetime, time, timezone
from typing import Optional


def _utc_if_aware(value: datetime) -> datetime:
    """Convert an aware datetime to UTC and leave a naive datetime alone."""
    if value.utcoffset() is not None:
        return value.astimezone(timezone.utc)
    return value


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
        odt: time | datetime,
        actual_departure: Optional[time | datetime],
    ) -> int:
        """Return the departure band.

        Band 0: departed on time or early.
        Band -1: not yet departed.
        Band N > 0: N minutes late.
        """
        if actual_departure is None:
            return -1

        if isinstance(odt, datetime) and isinstance(
            actual_departure, datetime
        ):
            elapsed = (
                _utc_if_aware(actual_departure) - _utc_if_aware(odt)
            ).total_seconds()
            return max(0, int(elapsed // 60))
        if not isinstance(odt, time) or not isinstance(
            actual_departure, time
        ):
            raise TypeError("departure times must both include dates or not")

        odt_minutes = odt.hour * 60 + odt.minute
        departure_minutes = (
            actual_departure.hour * 60 + actual_departure.minute
        )
        late_minutes = departure_minutes - odt_minutes

        return max(0, late_minutes)

    def should_notify_departure(
        self,
        previous_band: Optional[int],
        odt: time | datetime,
        actual_departure: Optional[time | datetime],
        current_time: Optional[time | datetime] = None,
    ) -> bool:
        """Return whether to notify about departure status.

        Do not notify before the ODT. Notify on status changes.
        """
        if current_time is not None:
            if isinstance(current_time, datetime) and isinstance(
                odt, datetime
            ):
                if _utc_if_aware(current_time) < _utc_if_aware(odt):
                    return False
            elif isinstance(current_time, time) and isinstance(odt, time):
                if current_time < odt:
                    return False
            else:
                raise TypeError(
                    "check and origin times must both include dates"
                )

        current_band = self.departure_band(odt, actual_departure)

        if previous_band is None:
            return True

        return current_band != previous_band
