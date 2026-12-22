"""Load configured journeys for a check."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml


WEEKDAYS = {
    name: number for number, name in enumerate(
        ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
         "Saturday", "Sunday")
    )
}
LONDON = ZoneInfo("Europe/London")


@dataclass(frozen=True)
class Journey:
    """Describe one configured journey on a particular date."""

    journey_id: str
    label: str
    origin: str
    destination: str
    scheduled_departure: datetime
    service_id: str
    origin_date: date


def _text(mapping: dict, key: str) -> str:
    """Return a required, nonempty string from a mapping."""
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a nonempty string")
    return value


def _time(mapping: dict, key: str) -> time:
    """Parse a required local time."""
    value = _text(mapping, key)
    try:
        result = time.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{key} must be a valid time") from error
    if result.tzinfo is not None:
        raise ValueError(f"{key} must be a local time without an offset")
    return result


def _local_datetime(day: date, clock: time, fold: int) -> datetime:
    """Resolve a local time and reject times skipped by a clock change."""
    local = datetime.combine(day, clock, LONDON).replace(fold=fold)
    roundtrip = local.astimezone(timezone.utc).astimezone(LONDON)
    if roundtrip.replace(tzinfo=None) != local.replace(tzinfo=None):
        raise ValueError(f"local time {day} {clock} does not exist")
    return local


def load_journeys(
    path: Path, now: datetime
) -> tuple[list[Journey], int]:
    """Load journeys active at the supplied local date and time."""
    if now.utcoffset() is None:
        raise ValueError("check time must have a timezone")
    now = now.astimezone(LONDON)
    with path.open(encoding="utf-8") as file:
        config = yaml.safe_load(file)
    if not isinstance(config, dict):
        raise ValueError("configuration must be a mapping")
    days = config.get("commute_days")
    if not isinstance(days, list) or not all(
        isinstance(day, str) and day in WEEKDAYS for day in days
    ):
        raise ValueError("commute_days must contain valid weekday names")
    alerts = config.get("alerts")
    if not isinstance(alerts, dict):
        raise ValueError("alerts must be a mapping")
    band_size = alerts.get("delay_minutes")
    if type(band_size) is not int or band_size <= 0:
        raise ValueError("delay_minutes must be a positive integer")
    entries = config.get("journeys")
    if not isinstance(entries, list):
        raise ValueError("journeys must be a list")

    journeys = []
    labels = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("each journey must be a mapping")
        label = _text(entry, "label")
        if label in labels:
            raise ValueError(f"duplicate journey label: {label}")
        labels.add(label)
        service_id = _text(entry, "service_id")
        origin_days_before = entry.get("origin_days_before", 0)
        if type(origin_days_before) is not int or origin_days_before < 0:
            raise ValueError(
                "origin_days_before must be a nonnegative integer"
            )
        origin = _text(entry, "origin")
        destination = _text(entry, "destination")
        departure = _time(entry, "scheduled_departure")
        start = _time(entry, "check_from")
        end = _time(entry, "check_to")
        if start > end and not (departure >= start or departure <= end):
            raise ValueError(
                "overnight checking window must contain departure"
            )
        for offset in (-1, 0, 1):
            boarding_date = now.date() + timedelta(days=offset)
            if boarding_date.weekday() not in {
                WEEKDAYS[day] for day in days
            }:
                continue
            start_date = boarding_date
            end_date = boarding_date
            if start > end:
                if departure >= start:
                    end_date += timedelta(days=1)
                else:
                    start_date -= timedelta(days=1)
            window_start = _local_datetime(start_date, start, 0)
            window_end = _local_datetime(end_date, end, 1)
            scheduled = _local_datetime(boarding_date, departure, 0)
            if (
                window_start.astimezone(timezone.utc)
                <= now.astimezone(timezone.utc)
                <= window_end.astimezone(timezone.utc)
            ):
                journeys.append(
                    Journey(
                        journey_id=f"{boarding_date.isoformat()}:{label}",
                        label=label,
                        origin=origin,
                        destination=destination,
                        scheduled_departure=scheduled,
                        service_id=service_id,
                        origin_date=boarding_date - timedelta(
                            days=origin_days_before
                        ),
                    )
                )
    return journeys, band_size
