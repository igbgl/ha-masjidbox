"""Turn a Hub weekly schedule into aware datetimes.

Times are wall-clock HH:MM in the masjid's own timezone, so "today" is the
masjid's day, not Home Assistant's.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any

from .const import TIME_SENSOR_KEYS

PRAYERS = ("fajr", "dhuhr", "asr", "maghrib", "isha")


def _at(day: date, value: str | None, tz: tzinfo) -> datetime | None:
    if value is None:
        return None
    return datetime.combine(day, time.fromisoformat(value), tzinfo=tz).astimezone(UTC)


def _day_after_if_before(
    day: date, value: str | None, reference: str | None
) -> date:
    """HH:MM strings sort by time: an earlier value belongs to the next day."""
    if value is not None and reference is not None and value < reference:
        return day + timedelta(days=1)
    return day


def covers(schedule: dict[str, Any], day: date) -> bool:
    """Whether the schedule has a row for this day."""
    return any(row["date"] == day.isoformat() for row in schedule["data"])


def build_times(
    schedule: dict[str, Any], today: date, tz: tzinfo
) -> dict[str, datetime | None]:
    """Today's prayers, and the first service of the next Jumuah.

    Raises LookupError, TypeError or ValueError on a malformed schedule.
    """
    times: dict[str, datetime | None] = dict.fromkeys(TIME_SENSOR_KEYS)
    today_iso = today.isoformat()
    row = next(r for r in schedule["data"] if r["date"] == today_iso)

    times["sunrise"] = _at(today, row["sunrise"], tz)
    maghrib = row["prayers"]["maghrib"]["athan"]
    for prayer in PRAYERS:
        athan = row["prayers"][prayer]["athan"]
        iqamah = row["prayers"][prayer]["iqamah"]
        athan_day = iqamah_day = today
        if prayer == "isha":
            # In northern summers isha can fall after midnight.
            athan_day = _day_after_if_before(today, athan, maghrib)
            iqamah_day = _day_after_if_before(athan_day, iqamah, athan)
        times[f"{prayer}_adhan"] = _at(athan_day, athan, tz)
        times[f"{prayer}_iqamah"] = _at(iqamah_day, iqamah, tz)

    # No fallback when the masjid sets no Jumuah: never show a time it did not set.
    for day_row in schedule["data"]:
        services = day_row["jumuahServices"]
        if services and day_row["date"] >= today_iso:
            day = date.fromisoformat(day_row["date"])
            times["jumuah_adhan"] = _at(day, services[0]["athan"], tz)
            times["jumuah_iqamah"] = _at(day, services[0]["iqamah"], tz)
            break

    return times
