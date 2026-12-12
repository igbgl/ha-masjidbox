"""Data coordinator for MasjidBox."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta, tzinfo
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    MasjidboxApiError,
    MasjidboxAuthError,
    MasjidboxClient,
    MasjidboxNotFoundError,
    MasjidboxRateLimitError,
    MasjidboxScopeError,
    MasjidboxTransientError,
)
from .const import (
    CONF_ADDRESS,
    CONF_MASJID_ID,
    CONF_MASJID_NAME,
    CONF_POLL_INTERVAL,
    DEFAULT_POLL_INTERVAL_MINUTES,
    DOMAIN,
    ISSUE_MASJID_NOT_FOUND,
    KEY_TYPE_MASJID,
)
from .schedule import build_times, covers

_LOGGER = logging.getLogger(__name__)


def not_found_issue_id(entry: ConfigEntry) -> str:
    """Repair issue id for one config entry."""
    return f"{ISSUE_MASJID_NOT_FOUND}_{entry.entry_id}"


class MasjidboxCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Polls the weekly schedule and keeps it as a cache for short outages."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, client: MasjidboxClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                minutes=entry.options.get(
                    CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL_MINUTES
                )
            ),
        )
        self.entry = entry
        self.client = client
        self._schedule: dict[str, Any] | None = None
        self._tz: tzinfo | None = None
        self._retry_at: datetime | None = None
        self._cancel_midnight: Callable[[], None] | None = None

    def _today(self) -> date:
        return dt_util.utcnow().astimezone(self._tz).date()

    def _cache_is_usable(self) -> bool:
        return self._schedule is not None and covers(self._schedule, self._today())

    async def _async_update_data(self) -> dict[str, Any]:
        if (
            self._retry_at
            and dt_util.utcnow() < self._retry_at
            and self._cache_is_usable()
        ):
            return self._build()

        try:
            masjid_id = self.entry.data[CONF_MASJID_ID]
            schedule = await self.client.get_weekly(masjid_id)
            if (
                self.client.key_type == KEY_TYPE_MASJID
                and schedule["masjid"] != masjid_id
            ):
                raise MasjidboxNotFoundError("The key now serves another masjid")
            tz = await dt_util.async_get_time_zone(schedule["timezone"])
            if tz is None:
                raise MasjidboxApiError("Unknown timezone in response")
            today = dt_util.utcnow().astimezone(tz).date()
            # Validate before replacing the cache.
            if not covers(schedule, today):
                raise MasjidboxTransientError("Schedule does not cover today")
            build_times(schedule, today, tz)
            _ = schedule["links"]["report"]
        except MasjidboxAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except MasjidboxScopeError as err:
            # A masjid key's rights can be edited in the dashboard at any time.
            if self.client.key_type == KEY_TYPE_MASJID:
                raise ConfigEntryAuthFailed(str(err)) from err
            raise UpdateFailed(str(err)) from err
        except MasjidboxNotFoundError as err:
            # The terms require dropping a masjid that left MasjidBox.
            self._schedule = None
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                not_found_issue_id(self.entry),
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key=ISSUE_MASJID_NOT_FOUND,
                translation_placeholders={"name": self.entry.data[CONF_MASJID_NAME]},
            )
            raise UpdateFailed(f"Masjid not found: {err}") from err
        except MasjidboxTransientError as err:
            retry_after = None
            if isinstance(err, MasjidboxRateLimitError):
                retry_after = err.retry_after
                self._retry_at = dt_util.utcnow() + timedelta(seconds=retry_after)
            if self._cache_is_usable():
                _LOGGER.debug("Using cached schedule: %s", err)
                return self._build()
            raise UpdateFailed(str(err), retry_after=retry_after) from err
        except MasjidboxApiError as err:
            raise UpdateFailed(str(err)) from err
        except (LookupError, TypeError, ValueError) as err:
            raise UpdateFailed(f"Unexpected schedule format: {err!r}") from err

        self._schedule = schedule
        self._tz = tz
        self._retry_at = None
        ir.async_delete_issue(self.hass, DOMAIN, not_found_issue_id(self.entry))
        return self._build()

    def _build(self) -> dict[str, Any]:
        assert self._schedule is not None and self._tz is not None
        self._schedule_midnight()
        return {
            "masjid_name": self.entry.data[CONF_MASJID_NAME],
            "address": self.entry.data.get(CONF_ADDRESS),
            "times": build_times(self._schedule, self._today(), self._tz),
            "report_link": self._schedule["links"]["report"],
        }

    def _schedule_midnight(self) -> None:
        """Move to the next day at the masjid's midnight, without waiting for a poll."""
        self.cancel_midnight()
        midnight = datetime.combine(
            self._today() + timedelta(days=1), datetime.min.time(), tzinfo=self._tz
        )
        self._cancel_midnight = async_track_point_in_time(
            self.hass, self._handle_midnight, midnight
        )

    async def _handle_midnight(self, _now: datetime) -> None:
        self._cancel_midnight = None
        if self.last_update_success and self._cache_is_usable():
            self.async_set_updated_data(self._build())
        else:
            await self.async_request_refresh()

    @callback
    def cancel_midnight(self) -> None:
        """Cancel the pending day change."""
        if self._cancel_midnight:
            self._cancel_midnight()
            self._cancel_midnight = None
