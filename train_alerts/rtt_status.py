"""Read dated service status from the Realtime Trains API."""
import logging
from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import requests

from train_alerts.journey_config import Journey

logger = logging.getLogger(__name__)
BASE_URL = "https://data.rtt.io"
LONDON = ZoneInfo("Europe/London")


def _timestamp(value: str) -> datetime:
    """Parse an RTT timestamp with an explicit UTC offset."""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError("RTT timestamp is invalid") from error
    if parsed.utcoffset() is None:
        raise ValueError("RTT timestamp has no UTC offset")
    return parsed


def _mapping(value: object, name: str) -> dict:
    """Require an object in an RTT response."""
    if not isinstance(value, dict):
        raise ValueError(f"RTT {name} is not an object")
    return value


def _json(response: requests.Response) -> object:
    """Read an RTT JSON response without logging its contents."""
    try:
        return response.json()
    except ValueError as error:
        raise ValueError("RTT response is not valid JSON") from error


class RttStatus:
    """Fetch and expose status for the journey currently being checked."""

    def __init__(
        self,
        refresh_token: str,
        journeys: Iterable[Journey],
        session: requests.Session,
    ) -> None:
        """Store credentials, configured journeys and the HTTP session."""
        self._refresh_token = refresh_token
        self._journeys = {
            journey.journey_id: journey for journey in journeys
        }
        self._session = session
        self._access_token: Optional[str] = None
        self._current_id: Optional[str] = None
        self._available = False
        self._found = False
        self._cancelled = False
        self._alterations: tuple[str, ...] = ()
        self._odt: Optional[datetime] = None
        self._actual: Optional[datetime] = None
        self._delay: Optional[int] = None
        self._boarding_departed = False
        self._boarding_origin = False

    def _token(self) -> str:
        """Return a cached access token or exchange the refresh token."""
        if self._access_token is None:
            response = self._session.get(
                f"{BASE_URL}/api/get_access_token",
                headers={"Authorization": f"Bearer {self._refresh_token}"},
                timeout=10,
            )
            response.raise_for_status()
            payload = _mapping(_json(response), "token response")
            token = payload.get("token")
            if not isinstance(token, str) or not token:
                raise ValueError("RTT token response has no access token")
            self._access_token = token
        return self._access_token

    def _service(self, journey: Journey) -> requests.Response:
        """Query a service, refreshing an expired access token once."""
        identity = (
            f"gb-nr:{journey.service_id}:{journey.origin_date.isoformat()}"
        )
        for attempt in range(2):
            token = self._token()
            response = self._session.get(
                f"{BASE_URL}/rtt/service",
                params={"uniqueIdentity": identity},
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
            )
            if response.status_code != 401 or attempt == 1:
                return response
            self._access_token = None
        raise RuntimeError("unreachable RTT retry state")

    def prepare(self, journey_id: str) -> None:
        """Fetch current RTT data for a configured journey."""
        journey = self._journeys[journey_id]
        self._current_id = journey_id
        self._available = False
        self._found = False
        self._cancelled = False
        self._alterations = ()
        self._odt = None
        self._actual = None
        self._delay = None
        self._boarding_departed = False
        self._boarding_origin = False
        try:
            response = self._service(journey)
            if response.status_code in (204, 404):
                self._available = True
                return
            response.raise_for_status()
            self._parse(journey, _json(response))
        except requests.RequestException as error:
            logger.warning(
                "RTT data unavailable for %s (%s)",
                journey_id, type(error).__name__,
            )
            return
        except ValueError as error:
            logger.warning("RTT data invalid for %s: %s", journey_id, error)
            return
        self._available = True
        self._found = True

    def _parse(self, journey: Journey, payload: object) -> None:
        """Extract service, cancellation, origin and boarding information."""
        root = _mapping(payload, "response")
        service = _mapping(root.get("service"), "service")
        metadata = _mapping(service.get("scheduleMetadata"), "metadata")
        expected = (
            f"gb-nr:{journey.service_id}:{journey.origin_date.isoformat()}"
        )
        if metadata.get("uniqueIdentity") != expected:
            raise ValueError("RTT service identity does not match the journey")
        locations = service.get("locations")
        if not isinstance(locations, list) or not locations:
            raise ValueError("RTT service has no locations")

        calls = []
        departures = []
        boarding = []
        alterations = set()
        for item in locations:
            location = _mapping(item, "location")
            details = _mapping(location.get("location"), "location details")
            temporal = _mapping(location.get("temporalData"), "temporal data")
            departure = _mapping(temporal.get("departure", {}), "departure")
            arrival = _mapping(temporal.get("arrival", {}), "arrival")
            passing = _mapping(temporal.get("pass", {}), "pass")
            display = temporal.get("displayAs")
            cancelled = (
                display == "CANCELLED"
                or departure.get("isCancelled") is True
                or arrival.get("isCancelled") is True
            )
            if display in ("CANCELLED", "DIVERTED", "STARTS", "TERMINATES"):
                alterations.add(display)
            if cancelled:
                alterations.add("CANCELLED")
            if (
                temporal.get("scheduledCallType") is not None
                and "realtimeCallType" in temporal
                and temporal["realtimeCallType"] is None
            ):
                alterations.add("NO_CALL")
            scheduled = departure.get("scheduleAdvertised")
            events = (departure, arrival, passing)
            if any(
                event.get("scheduleAdvertised")
                or event.get("scheduleInternal")
                for event in events
            ):
                calls.append(cancelled)
            origin_time = scheduled or departure.get("scheduleInternal")
            if origin_time:
                if not isinstance(origin_time, str):
                    raise ValueError("RTT scheduled departure is invalid")
                departures.append((_timestamp(origin_time), location))
            short_codes = details.get("shortCodes", [])
            long_codes = details.get("longCodes", [])
            if not isinstance(short_codes, list) or not isinstance(
                long_codes, list
            ):
                raise ValueError("RTT location codes are invalid")
            codes = short_codes + long_codes
            if journey.origin in codes and scheduled:
                if not isinstance(scheduled, str):
                    raise ValueError("RTT boarding departure is invalid")
                local = _timestamp(scheduled).astimezone(LONDON)
                expected_time = journey.scheduled_departure.replace(
                    tzinfo=None
                )
                if local.replace(tzinfo=None) == expected_time:
                    boarding.append((location, departure))

        if len(boarding) != 1:
            raise ValueError("RTT service does not have one matching boarding")
        if not departures:
            raise ValueError("RTT service has no scheduled origin departure")
        origin_time, origin = min(
            departures, key=lambda item: item[0].astimezone(timezone.utc)
        )
        origin_temporal = _mapping(origin.get("temporalData"), "origin")
        origin_departure = _mapping(
            origin_temporal.get("departure"), "origin departure"
        )
        actual = origin_departure.get("realtimeActual")
        if actual is not None and not isinstance(actual, str):
            raise ValueError("RTT actual origin departure is invalid")
        self._odt = origin_time
        self._actual = _timestamp(actual) if actual is not None else None
        board_location, board_departure = boarding[0]
        self._boarding_origin = board_location is origin
        actual_boarding = board_departure.get("realtimeActual")
        forecast = (
            actual_boarding if actual_boarding is not None
            else board_departure.get("realtimeForecast")
        )
        self._boarding_departed = actual_boarding is not None
        if forecast is not None:
            if not isinstance(forecast, str):
                raise ValueError("RTT boarding forecast is invalid")
            planned = _timestamp(board_departure["scheduleAdvertised"])
            elapsed = (
                _timestamp(forecast).astimezone(timezone.utc)
                - planned.astimezone(timezone.utc)
            ).total_seconds()
            self._delay = int(elapsed // 60)
        self._cancelled = bool(calls) and all(calls)
        self._alterations = (
            () if self._cancelled else tuple(sorted(alterations))
        )

    def _require_journey(self, journey_id: str) -> None:
        """Require successfully prepared data for the requested journey."""
        if (
            journey_id != self._current_id
            or not self._available
            or not self._found
        ):
            raise ValueError("RTT journey has not been successfully prepared")

    def is_data_available(self) -> bool:
        """Return whether the latest RTT query succeeded."""
        return self._available

    def is_train_found(self, journey_id: str) -> bool:
        """Return whether RTT found the requested service."""
        if journey_id != self._current_id:
            raise ValueError("RTT journey has not been prepared")
        return self._found

    def get_cancellation_status(
        self, journey_id: str
    ) -> tuple[bool, tuple[str, ...]]:
        """Return cancellation and alteration status."""
        self._require_journey(journey_id)
        return self._cancelled, self._alterations

    def get_odt(self, journey_id: str) -> datetime:
        """Return the scheduled departure from the train's origin."""
        self._require_journey(journey_id)
        if self._odt is None:
            raise ValueError("RTT origin departure is unavailable")
        return self._odt

    def get_actual_departure(self, journey_id: str) -> Optional[datetime]:
        """Return the actual departure from the train's origin."""
        self._require_journey(journey_id)
        return self._actual

    def get_delay_minutes(self, journey_id: str) -> Optional[int]:
        """Return boarding delay, or None when no estimate is available."""
        self._require_journey(journey_id)
        return self._delay

    def has_departed_boarding_station(self, journey_id: str) -> bool:
        """Return whether the train has departed the boarding station."""
        self._require_journey(journey_id)
        return self._boarding_departed

    def is_boarding_origin(self, journey_id: str) -> bool:
        """Return whether boarding is at the train's origin."""
        self._require_journey(journey_id)
        return self._boarding_origin
