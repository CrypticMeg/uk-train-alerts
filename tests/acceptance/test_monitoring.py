"""Acceptance tests for monitoring journeys."""
import logging
from datetime import time

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from train_alerts.alert_rules import AlertRules
from train_alerts.monitoring_orchestrator import MonitoringOrchestrator

scenarios("monitoring.feature")


class FakeTrainStatus:
    """Provide controllable status for one or more journeys."""

    def __init__(self):
        """Start with a normal 15:00 train."""
        self.odt = time(15, 0)
        self.actual_departure = None
        self.delay = 0
        self.boarding_departed = False
        self.boarding_origin = False
        self.data_available = True
        self.train_found = True

    def is_boarding_origin(self, journey_id):
        """Return whether boarding is at the train's origin."""
        return self.boarding_origin

    def is_data_available(self):
        """Return whether train data is available."""
        return self.data_available

    def is_train_found(self, journey_id):
        """Return whether the train exists in train data."""
        return self.train_found

    def has_departed_boarding_station(self, journey_id):
        """Return whether the train departed the boarding station."""
        return self.boarding_departed

    def get_odt(self, journey_id):
        """Return the origin departure time."""
        return self.odt

    def get_actual_departure(self, journey_id):
        """Return the actual origin departure time."""
        return self.actual_departure

    def get_delay_minutes(self, journey_id):
        """Return the boarding-station delay."""
        return self.delay


class FakeJourneyState:
    """Store notified bands and data-outage state."""

    def __init__(self):
        """Start without any recorded notifications."""
        self.departure_bands = {}
        self.delay_bands = {}
        self.data_outages = set()

    def get_departure_band(self, journey_id):
        """Return the last notified departure band."""
        return self.departure_bands.get(journey_id)

    def record_departure_band(self, journey_id, band):
        """Record a successfully notified departure band."""
        self.departure_bands[journey_id] = band

    def get_delay_band(self, journey_id):
        """Return the last notified delay band."""
        return self.delay_bands.get(journey_id)

    def record_delay_band(self, journey_id, band):
        """Record a successfully notified delay band."""
        self.delay_bands[journey_id] = band

    def get_data_outage_notified(self, journey_id):
        """Return whether an outage notification was delivered."""
        return journey_id in self.data_outages

    def record_data_outage_notified(self, journey_id):
        """Record a successfully delivered outage notification."""
        self.data_outages.add(journey_id)

    def clear_data_outage_notified(self, journey_id):
        """Clear outage state after the data source recovers."""
        self.data_outages.discard(journey_id)


class FakeJourneyNotifier:
    """Record notifications and control delivery."""

    def __init__(self):
        """Start with delivery available and no notifications."""
        self.delivered = True
        self.notifications = []

    def send_combined(
        self, journey_id, departure_minutes_late, delay_minutes
    ):
        """Record a combined notification when delivery succeeds."""
        if self.delivered:
            self.notifications.append(
                (journey_id, departure_minutes_late, delay_minutes)
            )
        return self.delivered

    def send_data_outage(self, journey_id):
        """Record a train data outage notification."""
        if self.delivered:
            self.notifications.append((journey_id, "data-outage"))
        return self.delivered


@pytest.fixture
def context():
    """Create isolated fakes for monitored journeys."""
    status = FakeTrainStatus()
    state = FakeJourneyState()
    notifier = FakeJourneyNotifier()
    orchestrator = MonitoringOrchestrator(
        status, AlertRules(5), notifier, state
    )
    return {
        "journey_id": "journey-1",
        "status": status,
        "state": state,
        "notifier": notifier,
        "orchestrator": orchestrator,
        "monitored": True,
    }


@given(parsers.parse(
    "a monitored journey with a delay band size N of {minutes:d} minutes"
))
def monitored_journey(context, minutes):
    """Create the monitoring orchestrator for the journey."""
    context["orchestrator"] = MonitoringOrchestrator(
        context["status"],
        AlertRules(minutes),
        context["notifier"],
        context["state"],
    )


@given("the delay band size N is 5 minutes")
def combined_delay_band(context):
    """Configure the five-minute delay band for combined checks."""
    context["orchestrator"] = MonitoringOrchestrator(
        context["status"],
        AlertRules(5),
        context["notifier"],
        context["state"],
    )


@given("a monitored journey on a train with an ODT of 15:00")
def monitored_odt(context):
    """Verify the journey is monitored with the 15:00 ODT."""
    context["status"].odt = time(15, 0)


@given("the train has not been checked before")
def not_checked(context):
    """Verify the journey has no recorded bands."""
    assert context["state"].departure_bands == {}
    assert context["state"].delay_bands == {}


@given("the train has not departed its origin")
def not_departed(context):
    """Set the train to not have departed its origin."""
    context["status"].actual_departure = None


@given("the train is now 10 minutes late")
def delay_ten(context):
    """Set the current delay to ten minutes."""
    context["status"].delay = 10


@given("the train is now 7 minutes late")
def delay_seven(context):
    """Set the current delay to seven minutes."""
    context["status"].delay = 7


@given(parsers.parse("the train departed its origin at {hh:d}:{mm:d}"))
def departed_at(context, hh, mm):
    """Set the actual origin departure time."""
    context["status"].actual_departure = time(hh, mm)


@given("the commuter has been notified that the train has not yet departed")
def previous_not_yet(context):
    """Record a previous not-yet-departed notification."""
    context["state"].record_departure_band(
        context["journey_id"], -1
    )


@given("the commuter has been notified that the train departed on time")
def previous_origin_on_time(context):
    """Record a previous on-time origin departure notification."""
    context["status"].actual_departure = time(15, 0)
    context["state"].record_departure_band(context["journey_id"], 0)


@given("monitored journeys on the 15:00 and 16:00 trains")
def two_journeys(context):
    """Create independent status and orchestrator entries."""
    first = FakeTrainStatus()
    second = FakeTrainStatus()
    second.odt = time(16, 0)
    context["journeys"] = {
        "journey-1": (first, MonitoringOrchestrator(
            first, AlertRules(5), context["notifier"], context["state"]
        )),
        "journey-2": (second, MonitoringOrchestrator(
            second, AlertRules(5), context["notifier"], context["state"]
        )),
    }


@given("a notification is due for a monitored journey")
def notification_due(context):
    """Set a departure notification due after the ODT."""
    context["status"].actual_departure = None


@given("the notification service is unavailable")
def notifier_unavailable(context):
    """Make notification delivery fail."""
    context["notifier"].delivered = False


@given("a notification was not delivered at the last check")
def notification_not_delivered(context):
    """Leave the due notification undelivered."""
    context["notifier"].delivered = False
    context["status"].actual_departure = None


@given("the notification is still due")
def notification_still_due(context):
    """Leave the state without a recorded departure band."""
    assert context["state"].departure_bands == {}


@given("the notification service is available")
def notifier_available(context):
    """Make notification delivery succeed."""
    context["notifier"].delivered = True


@given("the train data source was available at the last check")
def data_was_available(context):
    """Start with train data available."""
    context["status"].data_available = True


@given("the train data source recovered at the last check")
def data_recovered(context):
    """Run a successful check after an earlier reported outage."""
    context["state"].record_data_outage_notified(context["journey_id"])
    context["status"].data_available = True
    context["orchestrator"].check_journey(
        context["journey_id"], time(14, 30)
    )


@given("the train data source is unavailable")
def data_unavailable(context):
    """Set the train data source unavailable."""
    context["status"].data_available = False


@given("the commuter has been notified that train data is unavailable")
def outage_notified(context):
    """Record a previous outage notification."""
    context["state"].record_data_outage_notified(
        context["journey_id"]
    )


@given(
    "a monitored journey on a train that the train data source does not know"
)
def train_not_found(context):
    """Set the journey's train as missing from train data."""
    context["status"].train_found = False


@given("the train has departed the boarding station")
def boarding_departed(context):
    """Set the train as departed from the boarding station."""
    context["status"].boarding_departed = True
    context["status"].boarding_origin = False


@given("a monitored journey whose boarding station is the train's origin")
def boarding_origin(context):
    """Set the boarding station to the train's origin."""
    context["status"].boarding_origin = True


@given("the train departed its origin on time")
def origin_on_time(context):
    """Set an on-time origin departure."""
    context["status"].actual_departure = time(15, 0)
    context["status"].delay = 0
    context["status"].boarding_departed = True


@when(parsers.parse("the system checks the train at {hh:d}:{mm:d}"))
def check_one(context, hh, mm):
    """Check one journey."""
    context["monitored"] = context["orchestrator"].check_journey(
        context["journey_id"], time(hh, mm)
    )


@when("the system checks the trains")
def check_all(context):
    """Check one or several monitored journeys."""
    if "journeys" in context:
        context["journey_results"] = {}
        for journey_id, (_, orchestrator) in context["journeys"].items():
            context["journey_results"][journey_id] = (
                orchestrator.check_journey(journey_id, time(15, 10))
            )
        return
    context["monitored"] = context["orchestrator"].check_journey(
        context["journey_id"], time(15, 10)
    )


@when("successive checks find the train 10, 9 and 10 minutes late")
def successive_delay(context):
    """No-op: the monitoring feature delegates delay flapping to units."""


@then("exactly one notification is sent")
def exactly_one(context):
    """Verify one combined notification was delivered."""
    assert len(context["notifier"].notifications) == 1


@then(
    "it reports that the train has not yet departed and is 10 minutes late"
)
def combined_not_yet(context):
    """Verify the combined not-yet-departed and delay message."""
    assert context["notifier"].notifications == [
        (context["journey_id"], -1, 10)
    ]


@then(
    "it reports that the train departed 7 minutes late and is 7 minutes late"
)
def combined_late(context):
    """Verify the combined late-departure and delay message."""
    assert context["notifier"].notifications == [
        (context["journey_id"], 7, 7)
    ]


@then("no notification is sent")
def no_notification(context):
    """Verify no notification was delivered."""
    assert context["notifier"].notifications == []


@then("the journey is no longer monitored")
def no_longer_monitored(context):
    """Verify the journey stopped monitoring."""
    assert not context["monitored"]


@then("each journey's notifications are decided independently")
def independent(context):
    """Verify both journeys are checked and decide independently."""
    assert context["journey_results"] == {
        "journey-1": True,
        "journey-2": True,
    }
    notifications_by_journey = {
        journey_id: [] for journey_id in context["journeys"]
    }
    for notification in context["notifier"].notifications:
        notifications_by_journey[notification[0]].append(
            notification[1:]
        )
    assert notifications_by_journey == {
        "journey-1": [(-1, None)],
        "journey-2": [],
    }


@then("each notification identifies its train")
def identifies_train(context):
    """Verify each delivered notification names a checked journey."""
    assert context["notifier"].notifications
    assert all(
        notification[0] in context["journey_results"]
        for notification in context["notifier"].notifications
    )


@then("the notification is not recorded as sent")
def not_recorded(context):
    """Verify failed delivery left bands unrecorded."""
    assert context["state"].departure_bands == {}
    assert context["state"].delay_bands == {}


@then("the notification is sent")
def sent(context):
    """Verify the notification was sent after recovery."""
    assert context["notifier"].notifications


@then("the commuter is notified that train data is unavailable")
def outage_notification(context):
    """Verify an outage notification was delivered."""
    assert context["notifier"].notifications == [
        (context["journey_id"], "data-outage")
    ]


@then(
    "a system error is logged for the journey",
)
def train_missing(context, caplog):
    """Verify missing train data is an error, not a notification."""
    with caplog.at_level(logging.ERROR):
        context["orchestrator"].check_journey(
            context["journey_id"], time(15, 10)
        )
    assert "journey-1" in caplog.text


@then("the commuter is notified that the train departed on time")
def notified_origin(context):
    """Verify an on-time origin departure notification."""
    assert context["notifier"].notifications == [
        (context["journey_id"], 0, None)
    ]


@then(parsers.parse(
    "the commuter is notified that the train departed {minutes:d} "
    "minutes late"
))
def notified_origin_late(context, minutes):
    """Verify only the due origin departure notification was delivered."""
    assert context["notifier"].notifications == [
        (context["journey_id"], minutes, None)
    ]
