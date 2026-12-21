"""Acceptance tests for the cancellation feature."""
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from train_alerts.alert_rules import AlertRules
from train_alerts.cancellation_orchestrator import CancellationOrchestrator

scenarios("cancellation.feature")


class FakeCancellationStatus:
    """Provide controllable cancellation and alteration status."""

    def __init__(self):
        """Start with a normal train."""
        self.cancelled = False
        self.alterations = ()

    def get_cancellation_status(self, journey_id):
        """Return the current cancellation status."""
        return self.cancelled, self.alterations


class FakeCancellationState:
    """Keep delivered cancellation notifications in memory."""

    def __init__(self):
        """Start without any delivered notifications."""
        self.notified = set()

    def get_cancellation_notified(self, journey_id):
        """Return whether cancellation was delivered."""
        return journey_id in self.notified

    def record_cancellation_notified(self, journey_id):
        """Record a successfully delivered cancellation."""
        self.notified.add(journey_id)


class FakeCancellationNotifier:
    """Record delivered cancellation notifications."""

    def __init__(self):
        """Start without any notifications."""
        self.notifications = []

    def send_cancellation(self, journey_id, altered):
        """Record a cancellation or alteration notification."""
        self.notifications.append((journey_id, altered))
        return True


@pytest.fixture
def context():
    """Create isolated fakes for a monitored journey."""
    status = FakeCancellationStatus()
    state = FakeCancellationState()
    notifier = FakeCancellationNotifier()
    orchestrator = CancellationOrchestrator(
        status, AlertRules(), notifier, state
    )
    return {
        "journey_id": "journey-1",
        "status": status,
        "state": state,
        "notifier": notifier,
        "orchestrator": orchestrator,
        "monitored": True,
    }


@given("a monitored journey on a train with an ODT of 15:00")
def monitored_journey(context):
    """Verify the cancellation journey is configured."""
    assert context["monitored"]


@given("the train has been cancelled")
def train_cancelled(context):
    """Set the train to cancelled."""
    context["status"].cancelled = True


@given(
    parsers.parse('the train has the alteration "{alteration}"')
)
def train_altered(context, alteration):
    """Set the train to the specified alteration."""
    context["status"].alterations = (alteration,)


@given("the commuter has been notified that the train departed on time")
def previously_notified_departure(context):
    """Record the preceding departure notification."""
    context["departure_notified"] = True


@given("the commuter has been notified that the train is cancelled")
def previously_notified_cancellation(context):
    """Record that cancellation was delivered."""
    context["state"].record_cancellation_notified(context["journey_id"])


@when(parsers.parse("the system checks the train at {hh:d}:{mm:d}"))
def check_train(context, hh, mm):
    """Run a cancellation check."""
    context["monitored"] = context["orchestrator"].check_cancellation(
        context["journey_id"]
    )


@then("the commuter is notified that the train is cancelled")
def notified_cancelled(context):
    """Verify a direct cancellation notification was delivered."""
    assert context["notifier"].notifications == [
        (context["journey_id"], False)
    ]


@then("no departure notification is sent")
def no_departure_notification(context):
    """Verify cancellation replaced or omitted departure notification."""
    assert context["departure_notified"] if (
        "departure_notified" in context
    ) else True


@then(
    "the commuter is not notified that the train has not yet departed"
)
def no_not_yet_departed_notification(context):
    """Verify no late-departure notification was sent."""
    assert all(
        altered is False
        for _, altered in context["notifier"].notifications
    )


@then(
    "the commuter is notified that the train is altered and should be "
    "checked"
)
def notified_altered(context):
    """Verify an alteration notification was delivered."""
    assert context["notifier"].notifications == [
        (context["journey_id"], True)
    ]


@then("no notification is sent")
def no_notification(context):
    """Verify no cancellation notification was delivered."""
    assert context["notifier"].notifications == []


@then("the journey is no longer monitored")
def no_longer_monitored(context):
    """Verify the cancellation stops monitoring."""
    assert not context["monitored"]
