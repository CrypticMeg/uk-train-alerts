"""Assemble the journey-checking components."""
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

import requests

from train_alerts.alert_rules import AlertRules
from train_alerts.batch_orchestrator import BatchOrchestrator
from train_alerts.cancellation_orchestrator import CancellationOrchestrator
from train_alerts.journey_config import Journey, load_journeys
from train_alerts.journey_orchestrator import JourneyOrchestrator
from train_alerts.monitoring_orchestrator import MonitoringOrchestrator
from train_alerts.ntfy_notifier import NtfyNotifier
from train_alerts.postgres_state import PostgresState, StateConnection
from train_alerts.rtt_status import RttStatus


def build_orchestrator(
    journeys: Iterable[Journey],
    delay_band_size: int,
    refresh_token: str,
    topic_url: str,
    session: requests.Session,
    connection: StateConnection,
) -> BatchOrchestrator:
    """Assemble status, notification and state adapters for a check."""
    journeys = tuple(journeys)
    if delay_band_size <= 0:
        raise ValueError("delay band size must be positive")
    if not refresh_token or not topic_url:
        raise ValueError("RTT refresh token and ntfy topic are required")
    if len({journey.journey_id for journey in journeys}) != len(journeys):
        raise ValueError("journey identities must be unique")
    status = RttStatus(refresh_token, journeys, session)
    notifier = NtfyNotifier(topic_url, journeys, session)
    state = PostgresState(connection)
    rules = AlertRules(delay_band_size)
    cancellation = CancellationOrchestrator(status, rules, notifier, state)
    monitoring = MonitoringOrchestrator(
        status, rules, notifier, state, manage_outage_recovery=False
    )
    journey = JourneyOrchestrator(cancellation, monitoring)
    return BatchOrchestrator(status, state, journey, monitoring)


def run_check(
    config_path: Path,
    now: datetime,
    refresh_token: str,
    topic_url: str,
    session: requests.Session,
    connection: StateConnection,
) -> None:
    """Load active journeys and run one monitoring check."""
    journeys, delay_band_size = load_journeys(config_path, now)
    if not journeys:
        return
    batch = build_orchestrator(
        journeys,
        delay_band_size,
        refresh_token,
        topic_url,
        session,
        connection,
    )
    batch.check_journeys(
        [journey.journey_id for journey in journeys],
        now,
    )
