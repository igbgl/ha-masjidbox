"""Client for the Masjidbox API (https://hub.masjidbox.com/docs)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

from .const import API_BASE

PRAYERS = ("fajr", "dhuhr", "asr", "maghrib", "isha")


class MasjidboxApiError(Exception):
    """Base API error."""


class MasjidboxConnectionError(MasjidboxApiError):
    """Network error, rate limit or server error: worth retrying."""


class MasjidboxAuthError(MasjidboxApiError):
    """The API key is missing, wrong, revoked or not allowed."""


class MasjidboxNotFoundError(MasjidboxApiError):
    """No masjid with this id."""


def _iso(day: date, clock: str | None, zone: ZoneInfo, add_days: int = 0) -> str | None:
    """A masjid's wall-clock `HH:MM` on `day`, as an aware ISO datetime."""
    if not clock:
        return None
    hour, minute = (int(part) for part in clock.split(":"))
    moment = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
    return (moment + timedelta(days=add_days)).isoformat()


def _row(item: dict[str, Any], zone: ZoneInfo) -> dict[str, Any]:
    """One day of the API schedule, as the rows the coordinator reads."""
    day = date.fromisoformat(item["date"])
    prayers = item["prayers"]
    maghrib = prayers["maghrib"]["athan"]

    def at(prayer: str, kind: str) -> str | None:
        clock = prayers[prayer][kind]
        # At high latitudes isha can fall after midnight.
        after_midnight = prayer == "isha" and bool(clock) and clock < maghrib
        return _iso(day, clock, zone, 1 if after_midnight else 0)

    row: dict[str, Any] = {
        "date": _iso(day, "12:00", zone),
        "sunrise": _iso(day, item.get("sunrise"), zone),
        "iqamah": {prayer: at(prayer, "iqamah") for prayer in PRAYERS},
    }
    for prayer in PRAYERS:
        row[prayer] = at(prayer, "athan")
    if item.get("jumuah"):
        row["jumuah"] = [_iso(day, clock, zone) for clock in item["jumuah"]]
    return row


class MasjidboxClient:
    """Reads masjids and prayer times with a project API key."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str) -> None:
        self._session = session
        self._api_key = api_key.strip()

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            async with self._session.get(
                f"{API_BASE}{path}",
                params=params,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                if resp.status in (401, 403):
                    raise MasjidboxAuthError(f"HTTP {resp.status}")
                if resp.status == 404:
                    raise MasjidboxNotFoundError(path)
                if resp.status >= 400:
                    raise MasjidboxConnectionError(f"HTTP {resp.status} for {path}")
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise MasjidboxConnectionError(str(err) or type(err).__name__) from err

    async def search(self, query: str) -> list[dict[str, Any]]:
        """Masjids matching a name, best first."""
        return (await self._get("/masjids/search", {"q": query.strip()}))["data"]

    async def fetch_timetable(self, masjid_id: str) -> dict[str, Any]:
        """Today and the six following days, in the masjid's timezone."""
        schedule = await self._get(f"/masjids/{masjid_id}/prayer-times/weekly")
        try:
            zone = ZoneInfo(schedule["timezone"])
            return {
                "timetable": [_row(item, zone) for item in schedule["data"]],
                "report_url": schedule["links"]["report"],
                "response": schedule,
            }
        except (KeyError, TypeError, ValueError) as err:
            raise MasjidboxApiError(f"Unexpected response: {err!r}") from err
