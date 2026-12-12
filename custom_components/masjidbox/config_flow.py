"""Config flow for MasjidBox."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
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
    MasjidboxScopeError,
    MasjidboxTransientError,
)
from .const import (
    CONF_ADDRESS,
    CONF_HUB_API_KEY,
    CONF_KEY_TYPE,
    CONF_MASJID,
    CONF_MASJID_ID,
    CONF_MASJID_NAME,
    CONF_POLL_INTERVAL,
    CONF_UNIQUE_ID,
    DASHBOARD_KEYS_URL,
    DEFAULT_POLL_INTERVAL_MINUTES,
    DOMAIN,
    HUB_URL,
    KEY_TYPE_MASJID,
    KEY_TYPE_PROJECT,
    MAX_POLL_INTERVAL_MINUTES,
    MIN_POLL_INTERVAL_MINUTES,
)

_LOGGER = logging.getLogger(__name__)

KEY_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
KEY_SCHEMA = vol.Schema({vol.Required(CONF_HUB_API_KEY): KEY_SELECTOR})
KEY_AND_MASJID_SCHEMA = KEY_SCHEMA.extend({vol.Required(CONF_MASJID): str})
PLACEHOLDERS = {"hub_url": HUB_URL, "dashboard_url": DASHBOARD_KEYS_URL}
KEY_STEPS = ["masjid_key", "personal_key"]


def _label(masjid: dict[str, Any]) -> str:
    where = masjid["address"]
    return f"{masjid['name']} ({where})" if where else masjid["name"]


class MasjidboxConfigFlow(ConfigFlow, domain=DOMAIN):
    """MasjidBox config flow."""

    VERSION = 2

    def __init__(self) -> None:
        self._api_key = ""
        self._key_type = KEY_TYPE_PROJECT
        # Only id, name and address are kept: the API also returns contact details.
        self._masjids: dict[str, dict[str, Any]] = {}

    async def _find(self, client: MasjidboxClient, query: str) -> None:
        """Project key: find masjids by `msj_…` id or name."""
        if query.startswith("msj_"):
            found = [await client.get_masjid(query)]
        else:
            found = await client.search(query)
        for masjid in found:
            if masjid["name"]:
                location = masjid.get("location") or {}
                self._masjids[masjid["id"]] = {
                    "id": masjid["id"],
                    "name": masjid["name"],
                    "address": location.get("address") or location.get("city"),
                }
        if not self._masjids:
            raise MasjidboxNotFoundError("No match")

    async def _load_own(self, client: MasjidboxClient) -> None:
        """Masjid key: the key says which masjid it belongs to."""
        masjid_id = await self._own_id(client)
        profile = await client.get_own_masjid()
        if profile["id"] not in (None, masjid_id):
            raise MasjidboxApiError("Schedule and profile have different masjid ids")
        address = (profile.get("contact") or {}).get("address")
        self._masjids[masjid_id] = {
            "id": masjid_id,
            "name": profile["name"] or masjid_id,
            "address": address,
        }

    @staticmethod
    async def _own_id(client: MasjidboxClient) -> str:
        masjid_id = (await client.get_weekly()).get("masjid")
        if not isinstance(masjid_id, str) or not masjid_id.startswith("msj_"):
            raise MasjidboxNotFoundError("No masjid id in the schedule")
        return masjid_id

    async def _check_key(
        self,
        api_key: str,
        key_type: str,
        call: Callable[[MasjidboxClient], Awaitable[None]],
    ) -> dict[str, str]:
        """Run a lookup with a key and keep the key if it works. Returns form errors."""
        own = key_type == KEY_TYPE_MASJID
        if own and not api_key.startswith("mbx_pk_"):
            # Never send a key that could change the masjid's times.
            secret = api_key.startswith("mbx_sk_")
            return {CONF_HUB_API_KEY: "secret_key" if secret else "invalid_auth"}
        self._masjids = {}
        client = MasjidboxClient(
            async_get_clientsession(self.hass), api_key, key_type
        )
        try:
            await call(client)
        except MasjidboxAuthError:
            return {CONF_HUB_API_KEY: "invalid_auth"}
        except MasjidboxScopeError:
            return {"base": "masjid_key_scope" if own else "personal_key_scope"}
        except MasjidboxNotFoundError:
            return {"base": "masjid_not_listed" if own else "masjid_not_found"}
        except MasjidboxRateLimitError:
            return {"base": "rate_limited"}
        except MasjidboxTransientError:
            return {"base": "cannot_connect"}
        except MasjidboxApiError as err:
            _LOGGER.warning("MasjidBox refused the lookup: %s", err)
            return {"base": "refused"}
        except (AttributeError, LookupError, TypeError) as err:
            # Not the traceback or body: the response holds contact details.
            _LOGGER.error("Unexpected MasjidBox response: %s", type(err).__name__)
            return {"base": "unknown"}
        self._api_key = api_key
        self._key_type = key_type
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the kind of key."""
        return self.async_show_menu(step_id="user", menu_options=KEY_STEPS)

    async def async_step_masjid_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The masjid's own key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._check_key(
                user_input[CONF_HUB_API_KEY].strip(), KEY_TYPE_MASJID, self._load_own
            )
            if not errors:
                if self.source == SOURCE_REAUTH:
                    # Confirm, so old sensors never move to another masjid unseen.
                    return await self.async_step_pick()
                return await self._finish(next(iter(self._masjids.values())))
        return self.async_show_form(
            step_id="masjid_key",
            data_schema=KEY_SCHEMA,
            errors=errors,
            description_placeholders=PLACEHOLDERS,
        )

    async def async_step_personal_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """A personal project key, and which masjid to show."""
        errors: dict[str, str] = {}
        if user_input is not None:
            query = user_input[CONF_MASJID].strip()
            if not query:
                errors[CONF_MASJID] = "masjid_not_found"
            else:
                errors = await self._check_key(
                    user_input[CONF_HUB_API_KEY].strip(),
                    KEY_TYPE_PROJECT,
                    lambda client: self._find(client, query),
                )
            if not errors:
                return await self.async_step_pick()
        return self.async_show_form(
            step_id="personal_key",
            data_schema=self.add_suggested_values_to_schema(
                KEY_AND_MASJID_SCHEMA, user_input
            ),
            errors=errors,
            description_placeholders=PLACEHOLDERS,
        )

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
            CONF_KEY_TYPE: self._key_type,
            CONF_MASJID_ID: masjid_id,
            CONF_MASJID_NAME: masjid["name"],
            CONF_ADDRESS: masjid["address"],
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
        """Key missing, rejected or short of a right."""
        if not entry_data.get(CONF_MASJID_ID):
            return await self.async_step_reauth_setup()
        if entry_data.get(CONF_KEY_TYPE) == KEY_TYPE_MASJID:
            return await self.async_step_reauth_masjid_key()
        return await self.async_step_reauth_personal_key()

    async def async_step_reauth_setup(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Entry from before the Hub API: choose the kind of key."""
        return self.async_show_menu(step_id="reauth_setup", menu_options=KEY_STEPS)

    async def async_step_reauth_masjid_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """New masjid key, or the same one after fixing its rights."""
        return await self._reauth_key_step(
            "reauth_masjid_key", KEY_TYPE_MASJID, user_input
        )

    async def async_step_reauth_personal_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """New personal key."""
        return await self._reauth_key_step(
            "reauth_personal_key", KEY_TYPE_PROJECT, user_input
        )

    async def _reauth_key_step(
        self, step_id: str, key_type: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """The masjid is known: ask only for a key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            entry = self._get_reauth_entry()
            masjid_id = entry.data[CONF_MASJID_ID]
            found_id = masjid_id

            async def check(client: MasjidboxClient) -> None:
                nonlocal found_id
                if key_type == KEY_TYPE_MASJID:
                    found_id = await self._own_id(client)
                else:
                    await client.get_masjid(masjid_id)

            errors = await self._check_key(
                user_input[CONF_HUB_API_KEY].strip(), key_type, check
            )
            if not errors and found_id != masjid_id:
                errors = {"base": "wrong_masjid"}
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_HUB_API_KEY: self._api_key}
                )
        return self.async_show_form(
            step_id=step_id,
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
