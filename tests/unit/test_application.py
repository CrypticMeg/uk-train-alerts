"""Test the assembled journey-checking components."""
from datetime import date, datetime
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import requests

from train_alerts.application import build_orchestrator, run_check
from train_alerts.journey_config import Journey


def response(payload):
    """Create a successful fake HTTP response."""
    result = Mock()
    result.status_code = 200
    result.json.return_value = payload
    return result


def test_assembled_checks_are_independent_and_remember_delivered_alerts(
    state_connection,
):
    """Check two services twice but send their due notification once."""
    timezone = ZoneInfo("Europe/London")
    journeys = [
        Journey(
            "2026-10-27:Night", "Night", "ABC", "XYZ",
            datetime(2026, 10, 27, 0, 30, tzinfo=timezone),
            "L00001", date(2026, 10, 26),
        ),
        Journey(
            "2026-10-27:Later", "Later", "DEF", "XYZ",
            datetime(2026, 10, 27, 1, 0, tzinfo=timezone),
            "L00002", date(2026, 10, 27),
        ),
    ]
    first = {
        "service": {
            "scheduleMetadata": {
                "uniqueIdentity": "gb-nr:L00001:2026-10-26",
            },
            "locations": [
                {
                    "location": {"shortCodes": ["ORG"]},
                    "temporalData": {
                        "departure": {
                            "scheduleAdvertised": "2026-10-26T23:55:00Z",
                            "realtimeActual": "2026-10-27T00:07:00Z",
                        },
                    },
                },
                {
                    "location": {"shortCodes": ["ABC"]},
                    "temporalData": {
                        "departure": {
                            "scheduleAdvertised": "2026-10-27T00:30:00Z",
                            "realtimeForecast": "2026-10-27T00:38:00Z",
                        },
                    },
                },
            ],
        }
    }
    second = {
        "service": {
            "scheduleMetadata": {
                "uniqueIdentity": "gb-nr:L00002:2026-10-27",
            },
            "locations": [
                {
                    "location": {"shortCodes": ["DEF"]},
                    "temporalData": {
                        "departure": {
                            "scheduleAdvertised": "2026-10-27T01:00:00Z",
                            "realtimeForecast": "2026-10-27T01:00:00Z",
                        },
                    },
                },
            ],
        }
    }
    session = Mock()

    def get(url, **kwargs):
        """Respond to token and service requests without a network."""
        if url.endswith("/api/get_access_token"):
            return response({"token": "test-token"})
        identity = kwargs["params"]["uniqueIdentity"]
        return response(first if identity.endswith("L00001:2026-10-26")
                        else second)

    session.get.side_effect = get
    batch = build_orchestrator(
        journeys, 5, "test-refresh-token", "https://ntfy.invalid/topic",
        session, state_connection,
    )
    now = datetime(2026, 10, 27, 0, 20, tzinfo=timezone)
    journey_ids = [journey.journey_id for journey in journeys]

    batch.check_journeys(journey_ids, now)
    batch.check_journeys(journey_ids, now)

    session.post.assert_called_once()
    message = session.post.call_args.kwargs["data"].decode()
    assert "Night" in message
    assert "12 minutes late" in message
    assert "8 minutes late" in message


def test_assembled_cancellation_is_retried_without_other_alerts(
    state_connection,
):
    """Retry a failed cancellation before stopping future checks."""
    timezone = ZoneInfo("Europe/London")
    journey = Journey(
        "2026-10-27:Morning", "Morning", "ABC", "XYZ",
        datetime(2026, 10, 27, 8, 0, tzinfo=timezone),
        "L00001", date(2026, 10, 27),
    )
    payload = {
        "service": {
            "scheduleMetadata": {
                "uniqueIdentity": "gb-nr:L00001:2026-10-27",
            },
            "locations": [{
                "location": {"shortCodes": ["ABC"]},
                "temporalData": {
                    "displayAs": "CANCELLED",
                    "departure": {
                        "scheduleAdvertised": "2026-10-27T08:00:00Z",
                        "realtimeForecast": "2026-10-27T08:10:00Z",
                    },
                },
            }],
        }
    }
    session = Mock()
    session.get.side_effect = [
        response({"token": "test-token"}), response(payload),
        response(payload),
    ]
    session.post.side_effect = [requests.ConnectionError(), response({})]
    batch = build_orchestrator(
        [journey], 5, "test-refresh-token", "https://ntfy.invalid/topic",
        session, state_connection,
    )
    now = datetime(2026, 10, 27, 8, 3, tzinfo=timezone)

    for _ in range(3):
        batch.check_journeys([journey.journey_id], now)

    assert session.post.call_count == 2
    assert session.get.call_count == 3
    assert all(
        "cancelled" in call.kwargs["data"].decode()
        for call in session.post.call_args_list
    )


def test_shared_rtt_outage_notifies_once_until_all_journeys_recover(
    state_connection,
):
    """Keep one outage across partial recoveries, then notify a new outage."""
    timezone = ZoneInfo("Europe/London")
    journeys = [
        Journey(
            f"2026-10-27:{label}", label, code, "XYZ",
            datetime(2026, 10, 27, 10, 0, tzinfo=timezone),
            service_id, date(2026, 10, 27),
        )
        for label, code, service_id in (
            ("First", "ABC", "L00001"), ("Second", "DEF", "L00002")
        )
    ]
    failed = {"L00001"}
    session = Mock()

    def get(url, **kwargs):
        """Return fake RTT data or simulate one service failing."""
        if url.endswith("/api/get_access_token"):
            return response({"token": "test-token"})
        identity = kwargs["params"]["uniqueIdentity"]
        service_id = identity.split(":")[1]
        if service_id in failed:
            raise requests.ConnectionError()
        code = "ABC" if service_id == "L00001" else "DEF"
        return response({
            "service": {
                "scheduleMetadata": {"uniqueIdentity": identity},
                "locations": [{
                    "location": {"shortCodes": [code]},
                    "temporalData": {
                        "departure": {
                            "scheduleAdvertised": "2026-10-27T10:00:00Z",
                        },
                    },
                }],
            },
        })

    session.get.side_effect = get
    batch = build_orchestrator(
        journeys, 5, "test-refresh-token", "https://ntfy.invalid/topic",
        session, state_connection,
    )
    journey_ids = [journey.journey_id for journey in journeys]
    now = datetime(2026, 10, 27, 9, 0, tzinfo=timezone)

    batch.check_journeys(journey_ids, now)
    failed.clear()
    failed.add("L00002")
    batch.check_journeys(journey_ids, now)
    assert session.post.call_count == 1

    failed.clear()
    batch.check_journeys(journey_ids, now)
    failed.add("L00001")
    batch.check_journeys(journey_ids, now)
    assert session.post.call_count == 2
    assert all(
        "unavailable" in call.kwargs["data"].decode()
        for call in session.post.call_args_list
    )


def test_run_check_loads_and_checks_active_journeys(
    tmp_path, monkeypatch,
):
    """Load the active journeys and run one assembled batch check."""
    timezone = ZoneInfo("Europe/London")
    now = datetime(2026, 10, 27, 8, 0, tzinfo=timezone)
    journey = Journey(
        "2026-10-27:Morning", "Morning", "ABC", "XYZ",
        datetime(2026, 10, 27, 8, 0, tzinfo=timezone),
        "L00001", date(2026, 10, 27),
    )
    batch = Mock()
    batch.check_journeys = Mock()

    def load_journeys(path, check_time):
        """Return one active journey for the test."""
        assert path == tmp_path / "config.yaml"
        assert check_time == now
        return [journey], 5

    monkeypatch.setattr(
        "train_alerts.application.load_journeys", load_journeys
    )
    monkeypatch.setattr(
        "train_alerts.application.build_orchestrator",
        Mock(return_value=batch),
    )
    session = Mock()
    connection = Mock()

    run_check(
        tmp_path / "config.yaml",
        now,
        "test-refresh-token",
        "https://ntfy.invalid/topic",
        session,
        connection,
    )

    batch.check_journeys.assert_called_once_with(
        ["2026-10-27:Morning"], now
    )
