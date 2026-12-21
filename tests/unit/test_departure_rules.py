"""Test departure notification rules."""
import pytest
from datetime import time

from train_alerts.alert_rules import AlertRules


@pytest.fixture
def rules():
    """Create alert rules for departure notifications."""
    return AlertRules()


class TestDepartureBand:
    """Test categorizing departure status into notification bands."""

    def test_on_time_departure_is_band_zero(self, rules):
        """A train departing at the ODT is in band 0 (on time)."""
        odt = time(15, 0)
        actual_departure = time(15, 0)
        assert rules.departure_band(odt, actual_departure) == 0

    def test_early_departure_is_band_zero(self, rules):
        """A train departing before the ODT is in band 0 (on time)."""
        odt = time(15, 0)
        actual_departure = time(14, 58)
        assert rules.departure_band(odt, actual_departure) == 0

    def test_delayed_departure_in_minutes_late(self, rules):
        """A train departing after the ODT reports minutes late."""
        odt = time(15, 0)
        actual_departure = time(15, 7)
        assert rules.departure_band(odt, actual_departure) == 7

    def test_not_departed_yet(self, rules):
        """A train that has not departed is in band -1."""
        odt = time(15, 0)
        actual_departure = None
        assert rules.departure_band(odt, actual_departure) == -1


class TestDepartureNotification:
    """Test whether to notify on departure status changes."""

    def test_first_check_notifies_on_time_departure(self, rules):
        """Notify on the first check when train departs on time."""
        odt = time(15, 0)
        actual_departure = time(15, 0)
        previous_band = None
        assert rules.should_notify_departure(
            previous_band, odt, actual_departure
        )

    def test_first_check_notifies_delayed_departure(self, rules):
        """Notify on the first check when train departs late."""
        odt = time(15, 0)
        actual_departure = time(15, 2)
        previous_band = None
        assert rules.should_notify_departure(
            previous_band, odt, actual_departure
        )

    def test_first_check_notifies_not_yet_departed(self, rules):
        """Notify on the first check after ODT when train not yet departed."""
        odt = time(15, 0)
        actual_departure = None
        previous_band = None
        assert rules.should_notify_departure(
            previous_band, odt, actual_departure
        )

    def test_first_check_before_odt_does_not_notify(self, rules):
        """Do not notify before the ODT even if train not yet departed."""
        odt = time(15, 0)
        actual_departure = None
        previous_band = None
        current_time = time(14, 58)
        assert not rules.should_notify_departure(
            previous_band, odt, actual_departure, current_time
        )

    def test_no_re_notification_on_time_departure(self, rules):
        """Do not re-notify after the train has departed on time."""
        odt = time(15, 0)
        actual_departure = time(15, 0)
        previous_band = 0
        assert not rules.should_notify_departure(
            previous_band, odt, actual_departure
        )

    def test_notify_when_departed_after_not_yet_departed(self, rules):
        """Notify when train departs after being reported as not yet gone."""
        odt = time(15, 0)
        actual_departure = time(15, 7)
        previous_band = -1
        assert rules.should_notify_departure(
            previous_band, odt, actual_departure
        )

    def test_no_notification_when_still_not_departed(self, rules):
        """Do not re-notify when train still has not departed."""
        odt = time(15, 0)
        actual_departure = None
        previous_band = -1
        assert not rules.should_notify_departure(
            previous_band, odt, actual_departure
        )

    def test_notify_when_departure_becomes_delayed(self, rules):
        """Notify when late departure is detected on first check."""
        odt = time(15, 0)
        actual_departure = time(15, 5)
        previous_band = None
        assert rules.should_notify_departure(
            previous_band, odt, actual_departure
        )
