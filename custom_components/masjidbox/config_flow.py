"""Config flow for MasjidBox."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    MasjidboxApiError,
    MasjidboxAuthError,
    MasjidboxClient,
    MasjidboxNotFoundError,
    MasjidboxRateLimitError,
    MasjidboxTransientError,
)
from .const import (
    CONF_ADDRESS,
    CONF_HUB_API_KEY,
    CONF_MASJID,
    CONF_MASJID_ID,
    CONF_MASJID_NAME,
    CONF_POLL_INTERVAL,
    CONF_UNIQUE_ID,
    DEFAULT_POLL_INTERVAL_MINUTES,
    DOMAIN,
    HUB_URL,
    MAX_POLL_INTERVAL_MINUTES,
    MIN_POLL_INTERVAL_MINUTES,
)

_LOGGER = logging.getLogger(__name__)

KEY_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
KEY_SCHEMA = vol.Schema({vol.Required(CONF_HUB_API_KEY): KEY_SELECTOR})
KEY_AND_MASJID_SCHEMA = KEY_SCHEMA.extend({vol.Required(CONF_MASJID): str})
PLACEHOLDERS = {"hub_url": HUB_URL}


def _label(masjid: dict[str, Any]) -> str:
    location = masjid.get("location") or {}
    where = location.get("address") or location.get("city")
    return f"{masjid['name']} ({where})" if where else masjid["name"]


class MasjidboxConfigFlow(ConfigFlow, domain=DOMAIN):
    """MasjidBox config flow."""

    VERSION = 2

    def __init__(self) -> None:
        self._api_key = ""
        self._masjids: dict[str, dict[str, Any]] = {}

    async def _lookup(self, api_key: str, masjid: str) -> dict[str, str]:
        """Find masjids by `msj_…` id or name. Returns form errors."""
        client = MasjidboxClient(async_get_clientsession(self.hass), api_key)
        try:
            if masjid.startswith("msj_"):
                found = [await client.get_masjid(masjid)]
            else:
                found = await client.search(masjid)
            self._masjids = {m["id"]: m for m in found if m["name"]}
        except MasjidboxAuthError:
            return {CONF_HUB_API_KEY: "invalid_auth"}
        except MasjidboxNotFoundError:
            return {"base": "masjid_not_found"}
        except MasjidboxRateLimitError:
            return {"base": "rate_limited"}
        except MasjidboxTransientError:
            return {"base": "cannot_connect"}
        except MasjidboxApiError as err:
            _LOGGER.warning("MasjidBox refused the lookup: %s", err)
            return {"base": "refused"}
        except (LookupError, TypeError):
            _LOGGER.exception("Unexpected MasjidBox lookup response")
            return {"base": "unknown"}
        if not self._masjids:
            return {"base": "masjid_not_found"}
        self._api_key = api_key
        return {}

    async def _key_and_masjid_step(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = user_input[CONF_HUB_API_KEY].strip()
            query = user_input[CONF_MASJID].strip()
            if not query:
                errors[CONF_MASJID] = "masjid_not_found"
            else:
                errors = await self._lookup(api_key, query)
            if not errors:
                return await self.async_step_pick()
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                KEY_AND_MASJID_SCHEMA, user_input
            ),
            errors=errors,
            description_placeholders=PLACEHOLDERS,
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the key and the masjid."""
        return await self._key_and_masjid_step("user", user_input)

    async def async_step_pick(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose among the masjids found."""
        if user_input is not None:
            return await self._finish(self._masjids[user_input[CONF_MASJID_ID]])
        options = [
            SelectOptionDict(value=masjid_id, label=_label(masjid))
            for masjid_id, masjid in self._masjids.items()
        ]
        return self.async_show_form(
            step_id="pick",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_MASJID_ID, default=options[0]["value"]
                    ): SelectSelector(SelectSelectorConfig(options=options))
                }
            ),
        )

    async def _finish(self, masjid: dict[str, Any]) -> ConfigFlowResult:
        masjid_id = masjid["id"]
        data = {
            CONF_HUB_API_KEY: self._api_key,
            CONF_MASJID_ID: masjid_id,
            CONF_MASJID_NAME: masjid["name"],
            CONF_ADDRESS: (masjid.get("location") or {}).get("address"),
        }
        if self.source == SOURCE_REAUTH:
            entry = self._get_reauth_entry()
            other = self.hass.config_entries.async_entry_for_domain_unique_id(
                DOMAIN, masjid_id
            )
            if other and other.entry_id != entry.entry_id:
                return self.async_abort(reason="already_configured")
            # CONF_UNIQUE_ID stays the old slug, so entities keep their history.
            return self.async_update_reload_and_abort(
                entry, unique_id=masjid_id, data_updates=data
            )

        await self.async_set_unique_id(masjid_id)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=masjid["name"],
            data={CONF_UNIQUE_ID: masjid_id, **data},
            options={CONF_POLL_INTERVAL: DEFAULT_POLL_INTERVAL_MINUTES},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Key missing or rejected."""
        if entry_data.get(CONF_MASJID_ID):
            return await self.async_step_reauth_key()
        return await self.async_step_reauth_masjid()

    async def async_step_reauth_masjid(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Entry from before the Hub API: ask for the key and the masjid."""
        return await self._key_and_masjid_step("reauth_masjid", user_input)

    async def async_step_reauth_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The masjid is known: ask only for a new key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            masjid_id = self._get_reauth_entry().data[CONF_MASJID_ID]
            errors = await self._lookup(
                user_input[CONF_HUB_API_KEY].strip(), masjid_id
            )
            if not errors:
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(),
                    data_updates={CONF_HUB_API_KEY: self._api_key},
                )
        return self.async_show_form(
            step_id="reauth_key",
            data_schema=KEY_SCHEMA,
            errors=errors,
            description_placeholders=PLACEHOLDERS,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> MasjidboxOptionsFlow:
        """Options flow."""
        return MasjidboxOptionsFlow()


class MasjidboxOptionsFlow(OptionsFlowWithReload):
    """Options for MasjidBox."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Poll interval."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_POLL_INTERVAL,
                        default=self.config_entry.options.get(
                            CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL_MINUTES
                        ),
                    ): vol.All(
                        vol.Coerce(int),
                        vol.Range(
                            min=MIN_POLL_INTERVAL_MINUTES,
                            max=MAX_POLL_INTERVAL_MINUTES,
                        ),
                    )
                }
            ),
        )
