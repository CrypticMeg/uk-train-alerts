"""Test loading configured train journeys."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from train_alerts.journey_config import load_journeys


CONFIG = """
commute_days: [Tuesday]
alerts:
  delay_minutes: 5
journeys:
  - label: Morning
    service_id: L00001
    origin: ABC
    destination: XYZ
    scheduled_departure: "08:00"
    check_from: "07:15"
    check_to: "08:45"
  - label: Afternoon
    service_id: L00002
    origin: XYZ
    destination: ABC
    scheduled_departure: "17:00"
    check_from: "16:15"
    check_to: "17:45"
"""


def local(year, month, day, hour, minute):
    """Create a London-aware check time."""
    return datetime(
        year, month, day, hour, minute, tzinfo=ZoneInfo("Europe/London")
    )


def test_loads_only_journeys_in_their_checking_window(tmp_path):
    """Select the configured journey and preserve its identifying details."""
    path = tmp_path / "journeys.yaml"
    path.write_text(CONFIG, encoding="utf-8")

    journeys, band_size = load_journeys(path, local(2026, 10, 27, 7, 30))

    assert band_size == 5
    assert len(journeys) == 1
    assert journeys[0].journey_id == "2026-10-27:Morning"
    assert journeys[0].origin == "ABC"
    assert journeys[0].destination == "XYZ"
    assert journeys[0].service_id == "L00001"
    assert journeys[0].origin_date.isoformat() == "2026-10-27"
    assert journeys[0].scheduled_departure.hour == 8
    assert journeys[0].scheduled_departure.minute == 0


def test_journey_state_identity_changes_with_the_date(tmp_path):
    """Keep the same journey on different days independent."""
    path = tmp_path / "journeys.yaml"
    path.write_text(CONFIG, encoding="utf-8")

    first, _ = load_journeys(path, local(2026, 10, 27, 7, 30))
    next_week, _ = load_journeys(path, local(2026, 11, 3, 7, 30))
    other_day, _ = load_journeys(path, local(2026, 10, 28, 7, 30))

    assert first[0].journey_id != next_week[0].journey_id
    assert other_day == []


def test_duplicate_labels_are_rejected(tmp_path):
    """Reject ambiguous journey identities instead of sharing their state."""
    path = tmp_path / "journeys.yaml"
    path.write_text(CONFIG.replace("Afternoon", "Morning"), encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate.*label"):
        load_journeys(path, local(2026, 10, 27, 7, 30))


@pytest.mark.parametrize(
    "config",
    [
        CONFIG.replace("Tuesday", "Notaday"),
        CONFIG.replace("delay_minutes: 5", "delay_minutes: 0"),
        CONFIG.replace('"08:00"', '"not a time"'),
        CONFIG.replace('"07:15"', '"09:00"').replace('"08:45"', '"07:00"'),
        CONFIG.replace("service_id: L00001", "service_id: ''"),
        CONFIG.replace(
            "service_id: L00001",
            "service_id: L00001\n    origin_days_before: -1",
        ),
    ],
)
def test_invalid_configuration_is_rejected(tmp_path, config):
    """Reject invalid days, bands, times and checking windows."""
    path = tmp_path / "journeys.yaml"
    path.write_text(config, encoding="utf-8")

    with pytest.raises(ValueError):
        load_journeys(path, local(2026, 10, 27, 7, 30))


def test_overnight_window_keeps_one_boarding_date_and_origin_date(tmp_path):
    """Keep the same journey identity on both sides of midnight."""
    config = CONFIG.replace('"08:00"', '"00:30"').replace(
        '"07:15"', '"23:00"'
    ).replace('"08:45"', '"01:00"').replace(
        "service_id: L00001", "service_id: L00001\n    origin_days_before: 1"
    )
    path = tmp_path / "journeys.yaml"
    path.write_text(config, encoding="utf-8")

    before, _ = load_journeys(path, local(2026, 10, 26, 23, 30))
    after, _ = load_journeys(path, local(2026, 10, 27, 0, 10))

    assert before[0].journey_id == after[0].journey_id
    assert after[0].journey_id == "2026-10-27:Morning"
    assert after[0].origin_date.isoformat() == "2026-10-26"


def test_requires_a_timezone_aware_check_time(tmp_path):
    """Reject a check time whose local date cannot be determined safely."""
    path = tmp_path / "journeys.yaml"
    path.write_text(CONFIG, encoding="utf-8")

    with pytest.raises(ValueError, match="timezone"):
        load_journeys(path, datetime(2026, 10, 27, 7, 30))


def test_check_time_is_converted_to_uk_local_time(tmp_path):
    """Use London time even when the caller provides a UTC clock."""
    path = tmp_path / "journeys.yaml"
    path.write_text(CONFIG, encoding="utf-8")

    journeys, _ = load_journeys(
        path, datetime.fromisoformat("2026-07-07T06:30:00+00:00")
    )

    assert journeys[0].journey_id == "2026-07-07:Morning"


def test_repeated_hour_uses_first_start_and_second_end(tmp_path):
    """Include checks after the clocks repeat an earlier wall time."""
    config = CONFIG.replace("Tuesday", "Sunday").replace(
        '"08:00"', '"01:45"'
    ).replace('"07:15"', '"01:30"').replace('"08:45"', '"02:30"')
    path = tmp_path / "journeys.yaml"
    path.write_text(config, encoding="utf-8")

    journeys, _ = load_journeys(
        path, datetime.fromisoformat("2026-10-25T01:15:00+00:00")
    )

    assert journeys[0].journey_id == "2026-10-25:Morning"


def test_nonexistent_spring_clock_time_is_an_error(tmp_path):
    """Reject a checking boundary skipped when the clocks move forward."""
    config = CONFIG.replace("Tuesday", "Sunday").replace(
        '"08:00"', '"02:00"'
    ).replace('"07:15"', '"01:30"').replace('"08:45"', '"02:30"')
    path = tmp_path / "journeys.yaml"
    path.write_text(config, encoding="utf-8")

    with pytest.raises(ValueError, match="does not exist"):
        load_journeys(path, local(2026, 3, 29, 0, 30))
