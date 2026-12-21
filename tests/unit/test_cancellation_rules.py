"""Test cancellation and alteration notification rules."""
import pytest

from train_alerts.alert_rules import AlertRules


@pytest.fixture
def rules():
    """Create alert rules for cancellation notifications."""
    return AlertRules()


@pytest.mark.parametrize(
    "alterations",
    [
        ("cancelled",),
        ("cancelled at the boarding station",),
        ("starts short of its planned origin",),
        ("terminates short of its planned terminus",),
        ("no longer calls at the boarding station",),
        ("diverted",),
    ],
)
def test_non_normal_status_is_a_cancellation(rules, alterations):
    """Treat cancellations and service alterations as cancellations."""
    assert rules.is_cancellation(True, alterations)


def test_normal_status_is_not_a_cancellation(rules):
    """Leave normal train status alone."""
    assert not rules.is_cancellation(False, ())


def test_first_cancellation_notifies(rules):
    """Notify when a cancellation is first seen."""
    assert rules.should_notify_cancellation(False)


def test_cancelled_status_notifies_only_once(rules):
    """Suppress later checks after the cancellation was notified."""
    assert not rules.should_notify_cancellation(True)
