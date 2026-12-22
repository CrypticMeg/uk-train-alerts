"""Test orchestration of cancellation notifications."""
from unittest.mock import Mock

from train_alerts.alert_rules import AlertRules
from train_alerts.cancellation_orchestrator import (
    CancellationOrchestrator,
    CancellationOutcome,
)


def make_orchestrator(
    cancelled=True,
    alterations=(),
    delivered=True,
    previously_notified=False,
):
    """Create an orchestrator with fake external components."""
    train_status = Mock()
    train_status.get_cancellation_status.return_value = (
        cancelled,
        alterations,
    )
    state = Mock()
    state.get_cancellation_notified.return_value = previously_notified
    notifier = Mock()
    notifier.send_cancellation.return_value = delivered
    orchestrator = CancellationOrchestrator(
        train_status, AlertRules(), notifier, state
    )
    return orchestrator, train_status, notifier, state


def test_cancellation_notifies_and_stops_monitoring():
    """Send and record a cancellation, then stop monitoring."""
    orchestrator, train_status, notifier, state = make_orchestrator()

    monitored = orchestrator.check_cancellation("journey-1")

    train_status.get_cancellation_status.assert_called_once_with("journey-1")
    notifier.send_cancellation.assert_called_once_with("journey-1", False)
    state.record_cancellation_notified.assert_called_once_with("journey-1")
    assert monitored == CancellationOutcome.STOP


def test_alteration_notifies_as_cancellation():
    """Send an alteration notification as a cancellation."""
    orchestrator, _, notifier, _ = make_orchestrator(
        cancelled=False,
        alterations=("diverted",),
    )

    monitored = orchestrator.check_cancellation("journey-1")

    notifier.send_cancellation.assert_called_once_with("journey-1", True)
    assert monitored == CancellationOutcome.STOP


def test_failed_delivery_keeps_monitoring_and_retries():
    """Leave a cancellation due and keep monitoring after failed delivery."""
    orchestrator, _, notifier, state = make_orchestrator(delivered=False)

    monitored = orchestrator.check_cancellation("journey-1")

    state.record_cancellation_notified.assert_not_called()
    assert monitored == CancellationOutcome.RETRY


def test_previously_notified_cancellation_stops_monitoring():
    """Do not re-notify a cancellation already delivered."""
    orchestrator, _, notifier, state = make_orchestrator(
        previously_notified=True
    )

    monitored = orchestrator.check_cancellation("journey-1")

    notifier.send_cancellation.assert_not_called()
    state.record_cancellation_notified.assert_not_called()
    assert monitored == CancellationOutcome.STOP


def test_normal_status_keeps_monitoring_without_notification():
    """Leave normal status monitored and do not notify."""
    orchestrator, _, notifier, state = make_orchestrator(cancelled=False)

    monitored = orchestrator.check_cancellation("journey-1")

    notifier.send_cancellation.assert_not_called()
    state.record_cancellation_notified.assert_not_called()
    assert monitored == CancellationOutcome.CONTINUE
