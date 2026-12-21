"""Acceptance tests for the departure feature."""
import pytest
from datetime import time
from pytest_bdd import given, parsers, scenarios, then, when

from train_alerts.alert_rules import AlertRules
from train_alerts.departure_orchestrator import DepartureOrchestrator

scenarios("departure.feature")


class FakeTrainStatus:
    """Provide a controllable departure time and ODT."""

    def __init__(self):
        """Start with an on-time train."""
        self.odt = time(15, 0)
        self.actual_departure = time(15, 0)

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
    }


@given("a monitored journey on a train with an ODT of 15:00")
def monitored_journey(context):
    """Create the departure orchestrator for the journey."""
    context["orchestrator"] = DepartureOrchestrator(
        context["status"],
        AlertRules(),
        context["notifier"],
        context["state"],
    )


@given("the train departed its origin at 15:00")
def train_departed_on_time(context):
    """Set the train to have departed at the ODT."""
    context["status"].actual_departure = time(15, 0)


@given("the train has not departed its origin")
def train_not_yet_departed(context):
    """Set the train to not yet have departed."""
    context["status"].actual_departure = None


@given(parsers.parse("the train departed its origin at {hh:d}:{mm:d}"))
def train_departed_at(context, hh, mm):
    """Set the train to have departed at a specific time."""
    context["status"].actual_departure = time(hh, mm)


@given("the commuter has been notified that the train departed on time")
def previous_notification_on_time(context):
    """Record that an on-time departure has been notified."""
    context["status"].actual_departure = time(15, 0)
    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 3)
    )
    context["notifier"].notifications.clear()


@given("the commuter has been notified that the train has not yet departed")
def previous_notification_not_yet_departed(context):
    """Record that a not-yet-departed status has been notified."""
    context["status"].actual_departure = None
    context["orchestrator"].check_departure(
        context["journey_id"], time(15, 3)
    )
    context["notifier"].notifications.clear()


@when(parsers.parse("the system checks the train at {hh:d}:{mm:d}"))
def check_train(context, hh, mm):
    """Run a departure check."""
    context["orchestrator"].check_departure(
        context["journey_id"], time(hh, mm)
    )


@then("the commuter is notified that the train departed on time")
def notified_departed_on_time(context):
    """Verify the journey was reported to have departed on time."""
    assert context["notifier"].notifications == [
        (context["journey_id"], 0)
    ]


@then("no departure notification is sent")
def no_departure_notification(context):
    """Verify no departure notification was delivered."""
    assert context["notifier"].notifications == []


@then("the commuter is notified that the train has not yet departed")
def notified_not_yet_departed(context):
    """Verify the journey was reported as not yet departed."""
    assert context["notifier"].notifications == [
        (context["journey_id"], -1)
    ]


@then(parsers.parse(
    "the commuter is notified that the train departed {minutes:d} "
    "minutes late"
))
def notified_departed_late(context, minutes):
    """Verify the journey was reported to have departed late."""
    assert context["notifier"].notifications == [
        (context["journey_id"], minutes)
    ]


@then("the commuter is not notified that the train has not yet departed")
def not_notified_not_yet_departed(context):
    """Verify no not-yet-departed notification is in the message."""
    if context["notifier"].notifications:
        journey_id, minutes = context["notifier"].notifications[0]
        assert minutes != -1
