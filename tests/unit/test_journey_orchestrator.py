"""Test coordination of cancellation and journey monitoring."""
from datetime import time
from unittest.mock import Mock

from train_alerts.journey_orchestrator import JourneyOrchestrator


def test_cancellation_stops_journey_monitoring():
    """Do not check departure or delay after cancellation is handled."""
    cancellation = Mock()
    cancellation.check_cancellation.return_value = False
    monitoring = Mock()
    orchestrator = JourneyOrchestrator(cancellation, monitoring)

    monitored = orchestrator.check_journey("journey-1", time(15, 3))

    cancellation.check_cancellation.assert_called_once_with("journey-1")
    monitoring.check_journey.assert_not_called()
    assert not monitored


def test_normal_cancellation_check_continues_journey_monitoring():
    """Pass a non-cancelled journey to departure and delay monitoring."""
    cancellation = Mock()
    cancellation.check_cancellation.return_value = True
    monitoring = Mock()
    monitoring.check_journey.return_value = True
    orchestrator = JourneyOrchestrator(cancellation, monitoring)

    monitored = orchestrator.check_journey("journey-1", time(15, 3))

    cancellation.check_cancellation.assert_called_once_with("journey-1")
    monitoring.check_journey.assert_called_once_with(
        "journey-1", time(15, 3)
    )
    assert monitored
