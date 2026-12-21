"""Test orchestration of delay notifications."""
from unittest.mock import Mock, call

from train_alerts.alert_rules import AlertRules
from train_alerts.orchestrator import Orchestrator


def make_orchestrator(previous_band=None, delay=7, delivered=True):
    """Create an orchestrator with fake external components."""
    train_status = Mock()
    train_status.get_delay_minutes.return_value = delay
    state = Mock()
    state.get_delay_band.return_value = previous_band
    notifier = Mock()
    notifier.send_delay.return_value = delivered
    orchestrator = Orchestrator(
        train_status, AlertRules(5), notifier, state
    )
    return orchestrator, train_status, notifier, state


def test_delayed_first_check_sends_and_records_band():
    """Send and record a delay when the first check enters a band."""
    orchestrator, train_status, notifier, state = make_orchestrator()

    orchestrator.check_delay("journey-1")

    train_status.get_delay_minutes.assert_called_once_with("journey-1")
    state.get_delay_band.assert_called_once_with("journey-1")
    notifier.send_delay.assert_called_once_with("journey-1", 7)
    state.record_delay_band.assert_called_once_with("journey-1", 1)


def test_unchanged_band_does_not_notify_or_record():
    """Leave state alone when the delay remains in the same band."""
    orchestrator, _, notifier, state = make_orchestrator(
        previous_band=1, delay=9
    )

    orchestrator.check_delay("journey-1")

    notifier.send_delay.assert_not_called()
    state.record_delay_band.assert_not_called()


def test_return_to_band_zero_reports_back_on_time():
    """Send a back-on-time event when a delay falls into band zero."""
    orchestrator, _, notifier, state = make_orchestrator(
        previous_band=1, delay=2
    )

    orchestrator.check_delay("journey-1")

    notifier.send_delay.assert_called_once_with("journey-1", None)
    state.record_delay_band.assert_called_once_with("journey-1", 0)


def test_failed_delivery_does_not_record_and_is_retried(caplog):
    """Retry a still-due notification after a failed delivery."""
    orchestrator, _, notifier, state = make_orchestrator(delivered=False)
    notifier.send_delay.side_effect = [False, True]

    orchestrator.check_delay("journey-1")
    state.record_delay_band.assert_not_called()
    assert "journey-1" in caplog.text

    orchestrator.check_delay("journey-1")

    assert notifier.send_delay.call_args_list == [
        call("journey-1", 7),
        call("journey-1", 7),
    ]
    state.record_delay_band.assert_called_once_with("journey-1", 1)
