"""Config flow for MasjidBox."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_API_KEY
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    MasjidboxApiError,
    MasjidboxAuthError,
    MasjidboxClient,
    MasjidboxConnectionError,
    MasjidboxNotFoundError,
)
from .const import (
    CONF_ADDRESS,
    CONF_INCLUDE_RAW,
    CONF_MASJID_ID,
    CONF_NAME,
    CONF_POLL_INTERVAL,
    CONF_QUERY,
    CONF_UNIQUE_ID,
    DEFAULT_INCLUDE_RAW,
    DEFAULT_POLL_INTERVAL_MINUTES,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


def _address(masjid: dict[str, Any]) -> str:
    location = masjid.get("location") or {}
    parts = (location.get(key) for key in ("address", "city", "country"))
    return ", ".join(part for part in parts if part)


def _label(masjid: dict[str, Any]) -> str:
    address = _address(masjid)
    return f"{masjid['name']} ({address})" if address else masjid["name"]


def _query_from_slug(slug: str) -> str:
    """A first search for an entry that only knows its old page slug."""
    return " ".join(word for word in slug.split("-") if not word.isdigit())


class MasjidboxConfigFlow(ConfigFlow, domain=DOMAIN):
    """MasjidBox config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._api_key = ""
        self._results: dict[str, dict[str, Any]] = {}

    async def _call(self, errors: dict[str, str], request) -> Any:
        try:
            return await request
        except MasjidboxAuthError:
            errors["base"] = "invalid_auth"
        except MasjidboxNotFoundError:
            errors["base"] = "not_found"
        except MasjidboxConnectionError:
            errors["base"] = "cannot_connect"
        except MasjidboxApiError:
            _LOGGER.exception("MasjidBox request failed")
            errors["base"] = "unknown"
        return None

    def _client(self, api_key: str) -> MasjidboxClient:
        return MasjidboxClient(async_get_clientsession(self.hass), api_key)

    async def _search_form(
        self, step_id: str, user_input: dict[str, Any] | None, query: str
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._api_key = user_input[CONF_API_KEY].strip()
            query = user_input[CONF_QUERY]
            found = await self._call(errors, self._client(self._api_key).search(query))
            if found:
                self._results = {masjid["id"]: masjid for masjid in found}
                return await self.async_step_pick()
            if found == []:
                errors["base"] = "no_results"

        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_API_KEY): str,
                    vol.Required(CONF_QUERY, default=query): str,
                }
            ),
            errors=errors,
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._search_form("user", user_input, "")

    async def async_step_pick(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            masjid = self._results[user_input[CONF_MASJID_ID]]
            data = {
                CONF_API_KEY: self._api_key,
                CONF_MASJID_ID: masjid["id"],
                CONF_NAME: masjid["name"],
                CONF_ADDRESS: _address(masjid),
            }
            reauth = self.source == "reauth"
            if not reauth:
                await self.async_set_unique_id(masjid["id"])
                self._abort_if_unique_id_configured()
                if any(
                    entry.data.get(CONF_MASJID_ID) == masjid["id"]
                    for entry in self._async_current_entries()
                ):
                    return self.async_abort(reason="already_configured")

            client = self._client(self._api_key)
            if await self._call(errors, client.fetch_timetable(masjid["id"])):
                if reauth:
                    # CONF_UNIQUE_ID is kept, so entity ids do not change.
                    return self._finish_reauth(data)
                return self.async_create_entry(
                    title=masjid["name"],
                    data={CONF_UNIQUE_ID: masjid["id"], **data},
                    options={
                        CONF_POLL_INTERVAL: DEFAULT_POLL_INTERVAL_MINUTES,
                        CONF_INCLUDE_RAW: DEFAULT_INCLUDE_RAW,
                    },
                )

        return self.async_show_form(
            step_id="pick",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MASJID_ID): vol.In(
                        {key: _label(value) for key, value in self._results.items()}
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        if entry_data.get(CONF_MASJID_ID):
            return await self.async_step_reauth_key()
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Entry from before the API: a key, then pick the masjid again."""
        slug = self._get_reauth_entry().data[CONF_UNIQUE_ID]
        return await self._search_form(
            "reauth_confirm", user_input, _query_from_slug(slug)
        )

    async def async_step_reauth_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The stored key was refused: ask for a new one."""
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            masjid_id = self._get_reauth_entry().data[CONF_MASJID_ID]
            client = self._client(api_key)
            if await self._call(errors, client.fetch_timetable(masjid_id)):
                return self._finish_reauth({CONF_API_KEY: api_key})

        return self.async_show_form(
            step_id="reauth_key",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): str}),
            errors=errors,
        )

    def _finish_reauth(self, updates: dict[str, Any]) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, **updates}
        )
        self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_abort(reason="reauth_successful")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return MasjidboxOptionsFlow()


class MasjidboxOptionsFlow(OptionsFlow):
    """Options for MasjidBox."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_POLL_INTERVAL,
                        default=self.config_entry.options.get(
                            CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL_MINUTES
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=5, max=24 * 60)),
                    vol.Optional(
                        CONF_INCLUDE_RAW,
                        default=self.config_entry.options.get(
                            CONF_INCLUDE_RAW, DEFAULT_INCLUDE_RAW
                        ),
                    ): bool,
                }
            ),
        )
