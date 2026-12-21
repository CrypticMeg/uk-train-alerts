"""Test departure notification orchestration."""
import pytest
from datetime import time

from train_alerts.alert_rules import AlertRules
from train_alerts.departure_orchestrator import DepartureOrchestrator


class FakeTrainStatus:
    """Provide a controllable departure time."""

    def __init__(self):
        """Start with a train that hasn't departed."""
        self.odt = time(15, 0)
        self.actual_departure = None

    def get_odt(self, journey_id):
        """Return the origin departure time."""
        return self.odt

    def get_actual_departure(self, journey_id):
        """Return the actual departure time or None."""
        return self.actual_departure


class FakeDepartureState:
    """Keep notified departure bands in memory."""

    def __init__(self):
        """Start without any recorded bands."""
        self.bands = {}

    def get_departure_band(self, journey_id):
        """Return the last notified band for the journey."""
        return self.bands.get(journey_id)

    def record_departure_band(self, journey_id, band):
        """Record a successfully notified departure band."""
        self.bands[journey_id] = band


class FakeDepartureNotifier:
    """Record delivered departure notifications."""

    def __init__(self):
        """Start without any notifications."""
        self.notifications = []

    def send_departure(self, journey_id, departure_minutes_late):
        """Record a delivered departure notification."""
        self.notifications.append((journey_id, departure_minutes_late))
        return True


@pytest.fixture
def context():
    """Create isolated fakes for a monitored journey."""
    return {
        "journey_id": "journey-1",
        "status": FakeTrainStatus(),
        "state": FakeDepartureState(),
        "notifier": FakeDepartureNotifier(),
        "orchestrator": DepartureOrchestrator(
            FakeTrainStatus(),
            AlertRules(),
            FakeDepartureNotifier(),
            FakeDepartureState(),
        ),
    }


def test_on_time_departure_notifies(context):
    """Notify when train departs at its ODT."""
    context["status"].actual_departure = time(15, 0)
    context["orchestrator"] = DepartureOrchestrator(
        context["status"],
        AlertRules(),
        context["notifier"],
        context["state"],
    )
    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 3)
    )
    assert context["notifier"].notifications == [
        (context["journey_id"], 0)
    ]


def test_late_departure_notifies(context):
    """Notify when train departs late."""
    context["status"].actual_departure = time(15, 7)
    context["orchestrator"] = DepartureOrchestrator(
        context["status"],
        AlertRules(),
        context["notifier"],
        context["state"],
    )
    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 8)
    )
    assert context["notifier"].notifications == [
        (context["journey_id"], 7)
    ]


def test_not_yet_departed_notifies_after_odt(context):
    """Notify when train has not departed after its ODT."""
    context["status"].actual_departure = None
    context["orchestrator"] = DepartureOrchestrator(
        context["status"],
        AlertRules(),
        context["notifier"],
        context["state"],
    )
    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 3)
    )
    assert context["notifier"].notifications == [(context["journey_id"], -1)]


def test_no_notification_before_odt(context):
    """Do not notify before the ODT."""
    context["status"].actual_departure = None
    context["orchestrator"] = DepartureOrchestrator(
        context["status"],
        AlertRules(),
        context["notifier"],
        context["state"],
    )
    context["orchestrator"].check_departure(
        context["journey_id"], time(14, 58)
    )
    assert context["notifier"].notifications == []


def test_no_re_notification_on_time(context):
    """Do not re-notify after already notifying of on-time departure."""
    context["status"].actual_departure = time(15, 0)
    context["orchestrator"] = DepartureOrchestrator(
        context["status"],
        AlertRules(),
        context["notifier"],
        context["state"],
    )
    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 3)
    )
    context["notifier"].notifications.clear()

    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 8)
    )
    assert context["notifier"].notifications == []


def test_notify_when_departed_after_not_yet_departed(context):
    """Notify when train departs after being reported as not yet gone."""
    context["status"].actual_departure = None
    context["orchestrator"] = DepartureOrchestrator(
        context["status"],
        AlertRules(),
        context["notifier"],
        context["state"],
    )
    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 3)
    )
    context["notifier"].notifications.clear()

    context["status"].actual_departure = time(15, 7)
    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 8)
    )
    assert context["notifier"].notifications == [
        (context["journey_id"], 7)
    ]


def test_no_notification_when_still_not_departed(context):
    """Do not re-notify when train still has not departed."""
    context["status"].actual_departure = None
    context["orchestrator"] = DepartureOrchestrator(
        context["status"],
        AlertRules(),
        context["notifier"],
        context["state"],
    )
    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 3)
    )
    context["notifier"].notifications.clear()

    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 8)
    )
    assert context["notifier"].notifications == []
