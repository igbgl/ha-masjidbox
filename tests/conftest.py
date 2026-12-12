"""Fixtures built from the documented Hub API responses."""

from datetime import date, timedelta

import pytest

HUB = "https://hub.masjidbox.com/v1/masjids"
MASJID_ID = "msj_abc123defg"
WEEKLY_URL = f"{HUB}/{MASJID_ID}/prayer-times/weekly"
OWN_URL = "https://hub.masjidbox.com/v1/masjid"
OWN_WEEKLY_URL = f"{OWN_URL}/prayer-times/weekly"
REPORT = f"https://hub.masjidbox.com/report/{MASJID_ID}/ref"
MASJID = {
    "object": "masjid",
    "id": MASJID_ID,
    "name": "Test Masjid",
    "location": {"address": "Street 1, Town"},
    "links": {"report": REPORT},
    "timezone": "Europe/Berlin",
    "hasDonationCampaign": False,
}


def make_weekly(start="2026-12-12", tz="Europe/Berlin", services=None, **prayers):
    """A rolling week; `services` is put on its Friday."""
    first = date.fromisoformat(start)
    base = {
        "fajr": ("05:55", "06:10"),
        "dhuhr": ("12:02", "12:17"),
        "asr": ("13:58", "14:13"),
        "maghrib": ("16:16", "16:26"),
        "isha": ("18:03", "18:18"),
    } | prayers
    rows = []
    for offset in range(7):
        day = first + timedelta(days=offset)
        rows.append(
            {
                "date": day.isoformat(),
                "sunrise": "07:48",
                "prayers": {
                    name: {"athan": a, "iqamah": i} for name, (a, i) in base.items()
                },
                "jumuah": None,
                "jumuahServices": services if day.weekday() == 4 else None,
            }
        )
    return {
        "object": "prayer_times_schedule",
        "masjid": MASJID_ID,
        "timezone": tz,
        "period": {"start": rows[0]["date"], "end": rows[-1]["date"]},
        "data": rows,
        "source": {"type": "masjid", "status": "fresh"},
        "links": {"report": REPORT},
    }


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Load custom_components."""
