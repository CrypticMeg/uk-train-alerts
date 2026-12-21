"""Acceptance tests for the delay feature."""
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from train_alerts.alert_rules import AlertRules
from train_alerts.orchestrator import Orchestrator

scenarios("delay.feature")


class FakeTrainStatus:
    """Provide a controllable boarding-station delay."""

    def __init__(self):
        """Start with an on-time train."""
        self.delay = 0

    def get_delay_minutes(self, journey_id):
        """Return the current delay."""
        return self.delay


class FakeState:
    """Keep notified delay bands in memory."""

    def __init__(self):
        """Start without any recorded bands."""
        self.bands = {}

    def get_delay_band(self, journey_id):
        """Return the last notified band for the journey."""
        return self.bands.get(journey_id)

    def record_delay_band(self, journey_id, band):
        """Record a successfully notified delay band."""
        self.bands[journey_id] = band


class FakeNotifier:
    """Record delivered delay notifications."""

    def __init__(self):
        """Start without any notifications."""
        self.notifications = []

    def send_delay(self, journey_id, delay_minutes):
        """Record a delivered delay or back-on-time notification."""
        self.notifications.append((journey_id, delay_minutes))
        return True


@pytest.fixture
def context():
    """Create isolated fakes for a monitored journey."""
    return {
        "journey_id": "journey-1",
        "status": FakeTrainStatus(),
        "state": FakeState(),
        "notifier": FakeNotifier(),
    }


@given(parsers.parse(
    "a monitored journey with a delay band size N of {minutes:d} minutes"
))
def monitored_journey(context, minutes):
    """Create the delay orchestrator for the journey."""
    context["orchestrator"] = Orchestrator(
        context["status"], AlertRules(minutes),
        context["notifier"], context["state"],
    )


@given(parsers.parse(
    "the train was {minutes:d} minutes late at the last check"
))
def previous_delay(context, minutes):
    """Run the previous check and clear its notifications."""
    context["status"].delay = minutes
    context["orchestrator"].check_delay(context["journey_id"])
    context["notifier"].notifications.clear()


@given("the train has not been checked before")
def first_check(context):
    """Verify there is no recorded delay band."""
    assert context["state"].bands == {}


@given(parsers.parse("the train is now {minutes:d} minutes late"))
def current_delay(context, minutes):
    """Set the current delay."""
    context["status"].delay = minutes


@when("the system checks the train")
def check_train(context):
    """Run a delay check."""
    context["orchestrator"].check_delay(context["journey_id"])


@when("successive checks find the train 10, 9 and 10 minutes late")
def successive_checks(context):
    """Check each successive delay."""
    for delay in (10, 9, 10):
        context["status"].delay = delay
        context["orchestrator"].check_delay(context["journey_id"])


@then(parsers.parse(
    "the commuter is notified that the train is {minutes:d} minutes late"
))
def notified_of_delay(context, minutes):
    """Verify the exact delay was reported for the journey."""
    assert context["notifier"].notifications == [
        (context["journey_id"], minutes)
    ]


@then("the commuter is notified that the train is back on time")
def notified_on_time(context):
    """Verify the journey was reported back on time."""
    assert context["notifier"].notifications == [
        (context["journey_id"], None)
    ]


@then("exactly one delay notification is sent")
def one_notification(context):
    """Verify exactly one notification was delivered."""
    assert len(context["notifier"].notifications) == 1


@then("no delay notification is sent")
def no_notification(context):
    """Verify no notification was delivered."""
    assert context["notifier"].notifications == []


@then(parsers.parse("{count:d} delay notifications are sent"))
def notification_count(context, count):
    """Verify the number of delivered notifications."""
    assert len(context["notifier"].notifications) == count
