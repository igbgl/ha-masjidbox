"""Wall-clock times to datetimes."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from custom_components.masjidbox.schedule import build_times

from .conftest import make_weekly

BERLIN = ZoneInfo("Europe/Berlin")


def test_first_of_several_jumuah_services():
    week = make_weekly(
        services=[
            {"athan": "13:00", "iqamah": "13:20"},
            {"athan": "14:00", "iqamah": "14:15"},
        ]
    )
    times = build_times(week, date(2026, 12, 12), BERLIN)
    assert times["jumuah_adhan"] == datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    assert times["jumuah_iqamah"] == datetime(2026, 12, 18, 12, 20, tzinfo=UTC)


def test_no_jumuah_is_not_replaced_by_dhuhr():
    times = build_times(make_weekly(), date(2026, 12, 12), BERLIN)
    assert times["jumuah_adhan"] is None
    assert times["jumuah_iqamah"] is None


def test_null_iqamah():
    times = build_times(
        make_weekly(asr=("13:58", None)), date(2026, 12, 12), BERLIN
    )
    assert times["asr_adhan"] and times["asr_iqamah"] is None


def test_isha_after_midnight():
    week = make_weekly("2026-06-20", maghrib=("21:20", "21:25"), isha=("00:10", "00:20"))
    times = build_times(week, date(2026, 6, 20), BERLIN)
    assert times["isha_adhan"] == datetime(2026, 6, 20, 22, 10, tzinfo=UTC)
    assert times["isha_iqamah"] == datetime(2026, 6, 20, 22, 20, tzinfo=UTC)


def test_only_isha_iqamah_after_midnight():
    week = make_weekly("2026-06-20", maghrib=("21:20", "21:25"), isha=("23:55", "00:05"))
    times = build_times(week, date(2026, 6, 20), BERLIN)
    assert times["isha_adhan"] == datetime(2026, 6, 20, 21, 55, tzinfo=UTC)
    assert times["isha_iqamah"] == datetime(2026, 6, 20, 22, 5, tzinfo=UTC)


def test_dst_change():
    week = make_weekly("2027-03-27")
    before = build_times(week, date(2027, 3, 27), BERLIN)["dhuhr_adhan"]
    after = build_times(week, date(2027, 3, 28), BERLIN)["dhuhr_adhan"]
    assert (before.hour, after.hour) == (11, 10)
