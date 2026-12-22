"""Test RTT service status using documented response shapes."""
from datetime import date, datetime
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import requests

from train_alerts.journey_config import Journey
from train_alerts.rtt_status import RttStatus


JOURNEY = Journey(
    "2026-10-27:Night", "Night", "ABC", "XYZ",
    datetime(2026, 10, 27, 0, 30, tzinfo=ZoneInfo("Europe/London")),
    "L00001", date(2026, 10, 26),
)


def response(payload=None, status_code=200):
    """Create a fake RTT response."""
    result = Mock()
    result.status_code = status_code
    result.json.return_value = payload
    return result


def service():
    """Create a service with an origin departure and a boarding stop."""
    return {
        "service": {
            "scheduleMetadata": {
                "uniqueIdentity": "gb-nr:L00001:2026-10-26",
            },
            "locations": [
                {
                    "location": {"shortCodes": ["ORG"]},
                    "temporalData": {
                        "displayAs": "CALL",
                        "departure": {
                            "scheduleAdvertised": "2026-10-26T23:55:00Z",
                            "realtimeActual": "2026-10-27T00:07:00Z",
                        },
                    },
                },
                {
                    "location": {"shortCodes": ["ABC"]},
                    "temporalData": {
                        "displayAs": "CALL",
                        "departure": {
                            "scheduleAdvertised": "2026-10-27T00:30:00Z",
                            "realtimeForecast": "2026-10-27T00:38:00Z",
                        },
                    },
                },
            ],
        }
    }


def make_status(payload):
    """Create an RTT adapter with a fake HTTP session."""
    session = Mock()
    session.get.side_effect = [
        response({"token": "test-access-token"}), response(payload),
    ]
    return RttStatus("test-refresh-token", [JOURNEY], session), session


def test_fetches_the_dated_service_and_reports_overnight_status():
    """Read origin and boarding status from one dated service."""
    status, session = make_status(service())

    status.prepare(JOURNEY.journey_id)

    assert status.is_data_available()
    assert status.is_train_found(JOURNEY.journey_id)
    assert status.get_cancellation_status(JOURNEY.journey_id) == (False, ())
    assert status.get_odt(JOURNEY.journey_id).isoformat() == (
        "2026-10-26T23:55:00+00:00"
    )
    assert status.get_actual_departure(JOURNEY.journey_id).isoformat() == (
        "2026-10-27T00:07:00+00:00"
    )
    assert status.get_delay_minutes(JOURNEY.journey_id) == 8
    assert not status.has_departed_boarding_station(JOURNEY.journey_id)
    assert not status.is_boarding_origin(JOURNEY.journey_id)
    params = session.get.call_args_list[1].kwargs["params"]
    assert params["uniqueIdentity"] == "gb-nr:L00001:2026-10-26"


def test_missing_forecast_is_not_treated_as_on_time():
    """Return no delay when neither an actual nor forecast is supplied."""
    payload = service()
    departure = payload["service"]["locations"][1]["temporalData"]["departure"]
    del departure["realtimeForecast"]
    status, _ = make_status(payload)

    status.prepare(JOURNEY.journey_id)

    assert status.get_delay_minutes(JOURNEY.journey_id) is None


def test_partial_and_full_cancellations_are_distinguished():
    """Report a cancelled boarding stop as an alteration unless all cancel."""
    payload = service()
    locations = payload["service"]["locations"]
    locations[1]["temporalData"]["displayAs"] = "CANCELLED"
    status, _ = make_status(payload)
    status.prepare(JOURNEY.journey_id)
    cancelled, alterations = status.get_cancellation_status(JOURNEY.journey_id)
    assert not cancelled
    assert alterations

    locations[0]["temporalData"]["displayAs"] = "CANCELLED"
    status, _ = make_status(payload)
    status.prepare(JOURNEY.journey_id)
    assert status.get_cancellation_status(JOURNEY.journey_id) == (True, ())


def test_diversion_is_reported_as_an_alteration():
    """Treat a diverted location as an alteration of the planned train."""
    payload = service()
    payload["service"]["locations"][1]["temporalData"]["displayAs"] = (
        "DIVERTED"
    )
    status, _ = make_status(payload)

    status.prepare(JOURNEY.journey_id)

    cancelled, alterations = status.get_cancellation_status(JOURNEY.journey_id)
    assert not cancelled
    assert alterations == ("DIVERTED",)


def test_cancelled_boarding_stop_does_not_hide_unadvertised_origin():
    """Treat cancellation as partial if the train ran from a private origin."""
    payload = service()
    locations = payload["service"]["locations"]
    origin = locations[0]["temporalData"]["departure"]
    origin["scheduleInternal"] = origin.pop("scheduleAdvertised")
    locations[1]["temporalData"]["displayAs"] = "CANCELLED"
    status, _ = make_status(payload)

    status.prepare(JOURNEY.journey_id)

    cancelled, alterations = status.get_cancellation_status(JOURNEY.journey_id)
    assert not cancelled
    assert alterations


def test_actual_boarding_departure_takes_precedence_over_forecast():
    """Use the actual boarding time once the train has departed."""
    payload = service()
    departure = payload["service"]["locations"][1]["temporalData"]["departure"]
    departure["realtimeActual"] = "2026-10-27T00:42:00Z"
    status, _ = make_status(payload)

    status.prepare(JOURNEY.journey_id)

    assert status.has_departed_boarding_station(JOURNEY.journey_id)
    assert status.get_delay_minutes(JOURNEY.journey_id) == 12


def test_service_not_found_is_not_an_outage():
    """Treat the documented service 404 as a missing train."""
    status, session = make_status(None)
    session.get.side_effect = [
        response({"token": "test-access-token"}), response(status_code=404)
    ]

    status.prepare(JOURNEY.journey_id)

    assert status.is_data_available()
    assert not status.is_train_found(JOURNEY.journey_id)


def test_network_failure_marks_data_unavailable():
    """Report an unavailable source without using network access."""
    status, session = make_status(None)
    session.get.side_effect = requests.ConnectionError()

    status.prepare(JOURNEY.journey_id)

    assert not status.is_data_available()


def test_expired_access_token_is_refreshed():
    """Refresh an expired cached token and retry the service query once."""
    status, session = make_status(service())
    status.prepare(JOURNEY.journey_id)
    session.get.side_effect = [
        response(status_code=401),
        response({"token": "new-access-token"}),
        response(service()),
    ]

    status.prepare(JOURNEY.journey_id)

    assert status.is_data_available()
    assert status.is_train_found(JOURNEY.journey_id)
    assert session.get.call_args_list[-1].kwargs["headers"] == {
        "Authorization": "Bearer new-access-token"
    }


def test_malformed_location_is_an_unavailable_source(caplog):
    """Reject malformed location codes without crashing other checks."""
    payload = service()
    payload["service"]["locations"][1]["location"]["shortCodes"] = None
    status, _ = make_status(payload)

    status.prepare(JOURNEY.journey_id)

    assert not status.is_data_available()
    assert "RTT location codes are invalid" in caplog.text


def test_empty_actual_departure_is_not_treated_as_a_departure():
    """Reject an invalid actual time instead of ending monitoring."""
    payload = service()
    departure = payload["service"]["locations"][1]["temporalData"]["departure"]
    departure["realtimeActual"] = ""
    status, _ = make_status(payload)

    status.prepare(JOURNEY.journey_id)

    assert not status.is_data_available()
