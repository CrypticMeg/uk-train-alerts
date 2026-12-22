"""Test ntfy notification delivery without network access."""
from datetime import date, datetime
from unittest.mock import Mock

import requests

from train_alerts.journey_config import Journey
from train_alerts.ntfy_notifier import NtfyNotifier


def notifier():
    """Create a notifier with a fake HTTP client."""
    journey = Journey(
        "2026-10-27:Morning", "Morning", "ABC", "XYZ",
        datetime(2026, 10, 27, 8, 0), "L00001", date(2026, 10, 27),
    )
    session = Mock()
    client = NtfyNotifier("https://ntfy.invalid/topic", [journey], session)
    return client, session


def test_sends_combined_alert_with_train_identity():
    """Send departure and return-to-band-zero in one notification."""
    client, session = notifier()

    delivered = client.send_combined("2026-10-27:Morning", -1, 0)

    assert delivered
    _, kwargs = session.post.call_args
    message = kwargs["data"].decode()
    assert "08:00" in message
    assert "ABC" in message
    assert "XYZ" in message
    assert "not yet departed" in message
    assert "back on time" in message
    session.post.return_value.raise_for_status.assert_called_once_with()


def test_sends_cancellation_and_outage_messages():
    """Use distinct cancellation, alteration and data-outage messages."""
    client, session = notifier()
    journey_id = "2026-10-27:Morning"

    assert client.send_cancellation(journey_id, False)
    assert client.send_cancellation(journey_id, True)
    assert client.send_data_outage(journey_id)

    bodies = [
        item.kwargs["data"].decode() for item in session.post.call_args_list
    ]
    assert "cancelled" in bodies[0]
    assert "altered" in bodies[1]
    assert "unavailable" in bodies[2]
    assert "Morning" not in bodies[2]


def test_failed_http_delivery_is_reported_as_failure():
    """Leave a notification retryable when ntfy cannot accept it."""
    client, session = notifier()
    session.post.side_effect = requests.ConnectionError()

    assert not client.send_combined("2026-10-27:Morning", -1, None)
