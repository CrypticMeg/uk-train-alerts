"""Test orchestration across a journey's monitoring rules."""
from datetime import time
from unittest.mock import Mock

from train_alerts.alert_rules import AlertRules
from train_alerts.monitoring_orchestrator import MonitoringOrchestrator


def make_orchestrator():
    """Create a monitoring orchestrator with fake external components."""
    train_status = Mock()
    train_status.has_departed_boarding_station.return_value = False
    train_status.is_boarding_origin.return_value = False
    train_status.is_data_available.return_value = True
    train_status.is_train_found.return_value = True
    train_status.get_odt.return_value = time(15, 0)
    train_status.get_actual_departure.return_value = None
    train_status.get_delay_minutes.return_value = 10

    state = Mock()
    state.get_departure_band.return_value = None
    state.get_delay_band.return_value = None
    state.get_data_outage_notified.return_value = False

    notifier = Mock()
    notifier.send_combined.return_value = True
    notifier.send_data_outage.return_value = True

    orchestrator = MonitoringOrchestrator(
        train_status,
        AlertRules(delay_band_size=5),
        notifier,
        state,
    )
    return orchestrator, train_status, notifier, state


def test_combines_not_yet_departed_and_delayed_notifications():
    """Send one combined notification for two due journey changes."""
    orchestrator, _, notifier, state = make_orchestrator()

    orchestrator.check_journey("journey-1", time(15, 3))

    notifier.send_combined.assert_called_once_with("journey-1", -1, 10)
    state.record_departure_band.assert_called_once_with("journey-1", -1)
    state.record_delay_band.assert_called_once_with("journey-1", 2)


def test_combines_late_departure_with_new_delay_band():
    """Send one notification for late departure and a changed delay band."""
    orchestrator, train_status, notifier, state = make_orchestrator()
    train_status.get_actual_departure.return_value = time(15, 7)
    train_status.get_delay_minutes.return_value = 7
    state.get_departure_band.return_value = -1
    state.get_delay_band.return_value = None

    orchestrator.check_journey("journey-1", time(15, 8))

    notifier.send_combined.assert_called_once_with("journey-1", 7, 7)
    state.record_departure_band.assert_called_once_with("journey-1", 7)
    state.record_delay_band.assert_called_once_with("journey-1", 1)


def test_missing_delay_does_not_prevent_departure_notification():
    """Report a departure even when the boarding delay is unavailable."""
    orchestrator, train_status, notifier, state = make_orchestrator()
    train_status.get_delay_minutes.return_value = None

    monitored = orchestrator.check_journey("journey-1", time(15, 3))

    notifier.send_combined.assert_called_once_with("journey-1", -1, None)
    state.record_departure_band.assert_called_once_with("journey-1", -1)
    state.record_delay_band.assert_not_called()
    assert monitored


def test_missing_delay_does_not_change_notified_band():
    """Leave the previous delay band alone when delay data is missing."""
    orchestrator, train_status, notifier, state = make_orchestrator()
    train_status.get_delay_minutes.return_value = None
    state.get_departure_band.return_value = -1
    state.get_delay_band.return_value = 2

    monitored = orchestrator.check_journey("journey-1", time(15, 8))

    notifier.send_combined.assert_not_called()
    state.record_delay_band.assert_not_called()
    assert monitored


def test_combines_departure_and_back_on_time_notification():
    """Distinguish a return to band zero from no delay notification."""
    orchestrator, train_status, notifier, state = make_orchestrator()
    train_status.get_delay_minutes.return_value = 2
    state.get_delay_band.return_value = 1

    orchestrator.check_journey("journey-1", time(15, 3))

    notifier.send_combined.assert_called_once_with("journey-1", -1, 0)
    state.record_delay_band.assert_called_once_with("journey-1", 0)


def test_train_departed_boarding_station_stops_monitoring():
    """Stop without another alert when origin departure was already sent."""
    orchestrator, train_status, notifier, state = make_orchestrator()
    train_status.has_departed_boarding_station.return_value = True
    train_status.get_actual_departure.return_value = time(15, 0)
    state.get_departure_band.return_value = 0

    monitored = orchestrator.check_journey("journey-1", time(15, 8))

    notifier.send_combined.assert_not_called()
    assert not monitored


def test_boarding_departure_reports_due_origin_but_not_boarding_delay():
    """Send an outstanding origin departure before monitoring stops."""
    orchestrator, train_status, notifier, state = make_orchestrator()
    train_status.has_departed_boarding_station.return_value = True
    train_status.get_actual_departure.return_value = time(15, 7)
    state.get_departure_band.return_value = -1

    monitored = orchestrator.check_journey("journey-1", time(15, 8))

    notifier.send_combined.assert_called_once_with("journey-1", 7, None)
    state.record_departure_band.assert_called_once_with("journey-1", 7)
    state.record_delay_band.assert_not_called()
    assert not monitored


def test_boarding_departure_retries_failed_origin_notification():
    """Keep monitoring until the outstanding origin notification is sent."""
    orchestrator, train_status, notifier, state = make_orchestrator()
    train_status.has_departed_boarding_station.return_value = True
    train_status.get_actual_departure.return_value = time(15, 7)
    state.get_departure_band.return_value = -1
    notifier.send_combined.side_effect = [False, True]

    assert orchestrator.check_journey("journey-1", time(15, 8))
    state.record_departure_band.assert_not_called()
    assert not orchestrator.check_journey("journey-1", time(15, 13))

    assert notifier.send_combined.call_count == 2
    state.record_departure_band.assert_called_once_with("journey-1", 7)
    state.record_delay_band.assert_not_called()


def test_data_outage_notifies_once():
    """Notify once for an unavailable train data source."""
    orchestrator, train_status, notifier, state = make_orchestrator()
    train_status.is_data_available.return_value = False

    monitored = orchestrator.check_journey("journey-1", time(15, 8))

    notifier.send_data_outage.assert_called_once_with("journey-1")
    state.record_data_outage_notified.assert_called_once_with("journey-1")
    assert monitored


def test_repeated_data_outage_does_not_notify_again():
    """Suppress repeated outage notifications until recovery."""
    orchestrator, train_status, notifier, state = make_orchestrator()
    train_status.is_data_available.return_value = False
    state.get_data_outage_notified.return_value = True

    orchestrator.check_journey("journey-1", time(15, 8))

    notifier.send_data_outage.assert_not_called()
    state.record_data_outage_notified.assert_not_called()


def test_boarding_origin_notifies_on_time_then_stops():
    """Notify an on-time origin departure, then stop monitoring."""
    orchestrator, train_status, notifier, state = make_orchestrator()
    train_status.is_boarding_origin.return_value = True
    train_status.has_departed_boarding_station.return_value = True
    train_status.get_actual_departure.return_value = time(15, 0)
    train_status.get_delay_minutes.return_value = 0

    monitored = orchestrator.check_journey("journey-1", time(15, 3))

    notifier.send_combined.assert_called_once_with("journey-1", 0, None)
    state.record_departure_band.assert_called_once_with("journey-1", 0)
    assert not monitored
