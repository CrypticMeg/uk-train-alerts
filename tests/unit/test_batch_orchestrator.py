"""Test checks across independently monitored journeys."""
from datetime import time
from unittest.mock import Mock, call

from train_alerts.batch_orchestrator import BatchOrchestrator


def test_checks_each_active_journey_and_records_completed_journeys():
    """Prepare and check each journey, retaining completed state."""
    status = Mock()
    status.is_data_available.return_value = True
    status.is_train_found.return_value = True
    state = Mock()
    state.is_monitoring_stopped.return_value = False
    journey = Mock()
    journey.check_journey.side_effect = [False, True]
    monitoring = Mock()
    batch = BatchOrchestrator(status, state, journey, monitoring)

    batch.check_journeys(["first", "second"], time(15, 3))

    assert status.prepare.call_args_list == [call("first"), call("second")]
    assert journey.check_journey.call_args_list == [
        call("first", time(15, 3)), call("second", time(15, 3))
    ]
    state.record_monitoring_stopped.assert_called_once_with("first")
    monitoring.check_journey.assert_not_called()


def test_skips_completed_journeys_on_later_checks():
    """Do not fetch or check a journey already marked complete."""
    status, state, journey, monitoring = (Mock() for _ in range(4))
    state.is_monitoring_stopped.return_value = True
    batch = BatchOrchestrator(status, state, journey, monitoring)

    batch.check_journeys(["first"], time(15, 3))

    status.prepare.assert_not_called()
    journey.check_journey.assert_not_called()
    monitoring.check_journey.assert_not_called()
    state.clear_data_outage_notified.assert_not_called()


def test_unavailable_or_missing_data_is_handled_before_cancellation():
    """Run outage and missing-train handling without checking cancellation."""
    status = Mock()
    status.is_data_available.side_effect = [False, True]
    status.is_train_found.return_value = False
    state = Mock()
    state.is_monitoring_stopped.return_value = False
    journey, monitoring = Mock(), Mock()
    monitoring.check_journey.return_value = True
    batch = BatchOrchestrator(status, state, journey, monitoring)

    batch.check_journeys(["outage", "missing"], time(15, 3))

    journey.check_journey.assert_not_called()
    assert monitoring.check_journey.call_args_list == [
        call("outage", time(15, 3)), call("missing", time(15, 3))
    ]
    state.record_monitoring_stopped.assert_not_called()
