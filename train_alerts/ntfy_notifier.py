"""Send train notifications through ntfy."""
import logging
from collections.abc import Iterable
from typing import Optional

import requests

from train_alerts.journey_config import Journey

logger = logging.getLogger(__name__)


class NtfyNotifier:
    """Deliver journey alerts to an ntfy topic."""

    def __init__(
        self,
        topic_url: str,
        journeys: Iterable[Journey],
        session: requests.Session,
    ) -> None:
        """Store the topic, journey descriptions and HTTP session."""
        self._topic_url = topic_url
        self._journeys = {
            journey.journey_id: journey for journey in journeys
        }
        self._session = session

    def _send(self, journey_id: str, message: str) -> bool:
        """Send a journey-specific alert."""
        journey = self._journeys[journey_id]
        description = (
            f"{journey.label}: {journey.scheduled_departure:%H:%M} "
            f"{journey.origin} to {journey.destination}"
        )
        return self._post(f"{description}: {message}", journey_id)

    def _post(self, message: str, context: str) -> bool:
        """Send an alert and return whether ntfy accepted it."""
        try:
            response = self._session.post(
                self._topic_url,
                data=message.encode("utf-8"),
                headers={"Title": "Train alert"},
                timeout=10,
            )
            response.raise_for_status()
        except requests.RequestException as error:
            logger.warning(
                "ntfy delivery failed for %s (%s)",
                context, type(error).__name__,
            )
            return False
        return True

    def send_cancellation(self, journey_id: str, altered: bool) -> bool:
        """Send a cancellation or alteration alert."""
        message = (
            "The train is altered; please check."
            if altered else "The train is cancelled."
        )
        return self._send(journey_id, message)

    def send_data_outage(self, journey_id: str) -> bool:
        """Send a train-data outage alert."""
        return self._post("Train data is unavailable.", "RTT outage")

    def send_combined(
        self,
        journey_id: str,
        departure_minutes_late: Optional[int],
        delay_minutes: Optional[int],
    ) -> bool:
        """Send all departure and delay alerts due for a journey."""
        messages = []
        if departure_minutes_late is not None:
            if departure_minutes_late == -1:
                messages.append("The train has not yet departed its origin.")
            elif departure_minutes_late == 0:
                messages.append("The train departed its origin on time.")
            elif departure_minutes_late > 0:
                messages.append(
                    "The train departed its origin "
                    f"{departure_minutes_late} minutes late."
                )
            else:
                raise ValueError("invalid departure delay")
        if delay_minutes is not None:
            if delay_minutes == 0:
                messages.append("The train is back on time.")
            elif delay_minutes > 0:
                messages.append(
                    f"The train is {delay_minutes} minutes late at boarding."
                )
            else:
                raise ValueError("invalid boarding delay")
        if not messages:
            raise ValueError("no notification is due")
        return self._send(journey_id, " ".join(messages))
