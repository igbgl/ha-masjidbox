"""The MasjidBox prayer times integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import MasjidboxClient
from .const import (
    CONF_HUB_API_KEY,
    CONF_KEY_TYPE,
    CONF_MASJID_ID,
    CONF_POLL_INTERVAL,
    CONF_UNIQUE_ID,
    DEFAULT_POLL_INTERVAL_MINUTES,
    DOMAIN,
    KEY_TYPE_PROJECT,
    MAX_POLL_INTERVAL_MINUTES,
    MIN_POLL_INTERVAL_MINUTES,
)
from .coordinator import MasjidboxCoordinator, not_found_issue_id

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Version 1 read the website. Keep only the slug and the poll interval.

    In particular, the old `api_key` was the website's own key and must never
    reach the Hub API.
    """
    if entry.version > 2:
        return False
    if entry.version == 1:
        try:
            poll = int(entry.options[CONF_POLL_INTERVAL])
        except (KeyError, TypeError, ValueError):
            poll = DEFAULT_POLL_INTERVAL_MINUTES
        poll = min(MAX_POLL_INTERVAL_MINUTES, max(MIN_POLL_INTERVAL_MINUTES, poll))
        hass.config_entries.async_update_entry(
            entry,
            data={CONF_UNIQUE_ID: entry.data[CONF_UNIQUE_ID]},
            options={CONF_POLL_INTERVAL: poll},
            version=2,
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up MasjidBox from a config entry."""
    if not entry.data.get(CONF_HUB_API_KEY) or not entry.data.get(CONF_MASJID_ID):
        raise ConfigEntryAuthFailed("A MasjidBox Hub API key is required")

    try:
        client = MasjidboxClient(
            async_get_clientsession(hass),
            entry.data[CONF_HUB_API_KEY],
            entry.data.get(CONF_KEY_TYPE, KEY_TYPE_PROJECT),
        )
    except ValueError as err:
        raise ConfigEntryError(str(err)) from err
    coordinator = MasjidboxCoordinator(hass, entry, client)
    entry.async_on_unload(coordinator.cancel_midnight)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {"coordinator": coordinator}
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload MasjidBox config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        if not hass.data[DOMAIN]:
            hass.data.pop(DOMAIN, None)
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clear the repair issue along with the entry."""
    ir.async_delete_issue(hass, DOMAIN, not_found_issue_id(entry))
