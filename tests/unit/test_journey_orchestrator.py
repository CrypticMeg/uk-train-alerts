"""Test coordination of cancellation and journey monitoring."""
from datetime import time
from unittest.mock import Mock

from train_alerts.alert_rules import AlertRules
from train_alerts.cancellation_orchestrator import (
    CancellationOrchestrator,
    CancellationOutcome,
)
from train_alerts.journey_orchestrator import JourneyOrchestrator


def test_cancellation_stops_journey_monitoring():
    """Do not check departure or delay after cancellation is handled."""
    cancellation = Mock()
    cancellation.check_cancellation.return_value = CancellationOutcome.STOP
    monitoring = Mock()
    orchestrator = JourneyOrchestrator(cancellation, monitoring)

    monitored = orchestrator.check_journey("journey-1", time(15, 3))

    cancellation.check_cancellation.assert_called_once_with("journey-1")
    monitoring.check_journey.assert_not_called()
    assert not monitored


def test_normal_cancellation_check_continues_journey_monitoring():
    """Pass a non-cancelled journey to departure and delay monitoring."""
    cancellation = Mock()
    cancellation.check_cancellation.return_value = CancellationOutcome.CONTINUE
    monitoring = Mock()
    monitoring.check_journey.return_value = True
    orchestrator = JourneyOrchestrator(cancellation, monitoring)

    monitored = orchestrator.check_journey("journey-1", time(15, 3))

    cancellation.check_cancellation.assert_called_once_with("journey-1")
    monitoring.check_journey.assert_called_once_with(
        "journey-1", time(15, 3)
    )
    assert monitored


def test_failed_cancellation_suppresses_other_alerts_and_retries():
    """Suppress other alerts until cancellation delivery succeeds."""
    status = Mock()
    status.get_cancellation_status.return_value = (True, ())
    notifier = Mock()
    notifier.send_cancellation.side_effect = [False, True]
    state = Mock()
    state.get_cancellation_notified.return_value = False
    cancellation = CancellationOrchestrator(
        status, AlertRules(), notifier, state
    )
    monitoring = Mock()
    orchestrator = JourneyOrchestrator(cancellation, monitoring)

    assert orchestrator.check_journey("journey-1", time(15, 3))
    monitoring.check_journey.assert_not_called()
    state.record_cancellation_notified.assert_not_called()

    assert not orchestrator.check_journey("journey-1", time(15, 8))
    assert notifier.send_cancellation.call_count == 2
    monitoring.check_journey.assert_not_called()
    state.record_cancellation_notified.assert_called_once_with("journey-1")
