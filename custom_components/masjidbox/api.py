"""Client for the official MasjidBox Hub API (https://hub.masjidbox.com/docs)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import aiohttp

from .const import HUB_URL, KEY_TYPE_MASJID, KEY_TYPE_PROJECT

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=20)
DEFAULT_RETRY_AFTER = 60


class MasjidboxApiError(Exception):
    """The API refused the call or answered something unexpected."""


class MasjidboxAuthError(MasjidboxApiError):
    """Missing, malformed, unknown or revoked key."""


class MasjidboxScopeError(MasjidboxApiError):
    """The key lacks a right, or is of the other type."""


class MasjidboxNotFoundError(MasjidboxApiError):
    """No such masjid."""


class MasjidboxTransientError(MasjidboxApiError):
    """Network or server problem that may pass on a retry."""


class MasjidboxRateLimitError(MasjidboxTransientError):
    """Rate limit or quota reached."""

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def _retry_after(value: str | None) -> int:
    try:
        return max(1, int(value or ""))
    except ValueError:
        return DEFAULT_RETRY_AFTER


class MasjidboxClient:
    """Read-only client using the user's own key."""

    def __init__(
        self, session: aiohttp.ClientSession, api_key: str, key_type: str
    ) -> None:
        if key_type not in (KEY_TYPE_MASJID, KEY_TYPE_PROJECT):
            raise ValueError(f"Unknown key type: {key_type}")
        self._session = session
        self._api_key = api_key
        self.key_type = key_type

    async def search(self, query: str) -> list[dict[str, Any]]:
        """Masjids matching a name, best first."""
        data = (await self._get("/v1/masjids/search", {"q": query})).get("data")
        if not isinstance(data, list):
            raise MasjidboxApiError("Unexpected search response")
        return data

    async def get_masjid(self, masjid_id: str) -> dict[str, Any]:
        """One masjid by its `msj_…` id."""
        return await self._get(f"/v1/masjids/{quote(masjid_id, safe='')}")

    async def get_own_masjid(self) -> dict[str, Any]:
        """The organization a masjid key belongs to."""
        return await self._get("/v1/masjid")

    async def get_weekly(self, masjid_id: str | None = None) -> dict[str, Any]:
        """Prayer times from today to today + 6 days, in the masjid's timezone.

        A masjid key always gets its own masjid, whatever the id.
        """
        if self.key_type == KEY_TYPE_MASJID:
            return await self._get("/v1/masjid/prayer-times/weekly")
        if not masjid_id:
            raise ValueError("A project key needs a masjid id")
        return await self._get(
            f"/v1/masjids/{quote(masjid_id, safe='')}/prayer-times/weekly"
        )

    async def _get(
        self, path: str, params: dict[str, str] | None = None
    ) -> dict[str, Any]:
        try:
            async with self._session.get(
                f"{HUB_URL}{path}",
                params=params,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Accept": "application/json",
                },
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            ) as resp:
                try:
                    body = await resp.json(content_type=None)
                except ValueError:
                    body = None
                status = resp.status
                retry_after = resp.headers.get("Retry-After")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise MasjidboxTransientError(
                f"Request failed: {type(err).__name__}"
            ) from err

        if status == 200:
            if not isinstance(body, dict):
                raise MasjidboxTransientError("Response is not a JSON object")
            return body

        code = body.get("code") if isinstance(body, dict) else None
        message = f"HTTP {status} {code or ''}".strip()
        if status == 401:
            raise MasjidboxAuthError(message)
        if code == "INSUFFICIENT_SCOPE":
            raise MasjidboxScopeError(message)
        if code in ("MASJID_NOT_FOUND", "INVALID_MASJID_ID"):
            raise MasjidboxNotFoundError(message)
        if status == 429:
            raise MasjidboxRateLimitError(message, _retry_after(retry_after))
        if status >= 500:
            raise MasjidboxTransientError(message)
        raise MasjidboxApiError(message)
