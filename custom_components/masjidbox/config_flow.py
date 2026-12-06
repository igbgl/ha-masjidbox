"""Config flow for MasjidBox."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    MasjidboxClient,
    MasjidboxConnectionError,
    MasjidboxNotFoundError,
    MasjidboxParseError,
)
from .const import (
    CONF_INCLUDE_RAW,
    CONF_POLL_INTERVAL,
    CONF_UNIQUE_ID,
    DEFAULT_INCLUDE_RAW,
    DEFAULT_POLL_INTERVAL_MINUTES,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_UNIQUE_ID): str,
    }
)


class MasjidboxConfigFlow(ConfigFlow, domain=DOMAIN):
    """MasjidBox config flow."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            unique_id = user_input[CONF_UNIQUE_ID].strip()
            await self.async_set_unique_id(unique_id)
            self._abort_if_unique_id_configured()

            session = async_get_clientsession(self.hass)
            client = MasjidboxClient(session, unique_id)
            try:
                await client.fetch_timetable()
            except MasjidboxNotFoundError:
                errors["base"] = "invalid_unique_id"
            except MasjidboxParseError:
                errors["base"] = "discovery_failed"
            except MasjidboxConnectionError:
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("MasjidBox validation failed")
                errors["base"] = "unknown"
            else:
                return self.async_create_entry(
                    title=f"MasjidBox ({unique_id})",
                    data={CONF_UNIQUE_ID: unique_id},
                    options={
                        CONF_POLL_INTERVAL: DEFAULT_POLL_INTERVAL_MINUTES,
                        CONF_INCLUDE_RAW: DEFAULT_INCLUDE_RAW,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )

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
