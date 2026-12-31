"""Config flow for Shelly Cloud 2 integration."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN, CONF_SERVER, CONF_AUTH_KEY, CONF_DEVICE_IDS

_LOGGER = logging.getLogger(__name__)


def _parse_device_ids(raw: str) -> list[str]:
    """Parse a comma/newline-separated list of device IDs."""
    if raw is None:
        return []
    parts = raw.replace("\n", ",").split(",")
    return [p.strip() for p in parts if p.strip()]


def _device_ids_to_text(ids: list[str] | None) -> str:
    """Render device IDs list into a comma-separated string for the form."""
    if not ids:
        return ""
    return ", ".join(ids)


def _build_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    """Build the data entry schema for the user step."""
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_SERVER, default=defaults.get(CONF_SERVER, "")): str,
            vol.Required(CONF_AUTH_KEY, default=defaults.get(CONF_AUTH_KEY, "")): str,
            vol.Required(
                CONF_DEVICE_IDS,
                default=defaults.get(CONF_DEVICE_IDS, ""),
            ): str,
        }
    )


async def _validate_auth(
    hass: HomeAssistant, server: str, auth_key: str, device_ids: list[str]
) -> str | None:
    """Try the credentials against the API. Return an error key or None."""
    if not server.startswith(("http://", "https://")):
        server = f"https://{server}"
    try:
        async with async_get_clientsession(hass).post(
            f"{server.rstrip('/')}/v2/devices/api/get",
            params={"auth_key": auth_key},
            json={"ids": device_ids[:10], "select": ["status"]},
            timeout=15,
        ) as resp:
            if resp.status == 401:
                return "invalid_auth"
            if resp.status != 200:
                return "cannot_connect"
    except Exception:  # noqa: BLE001
        # Don't log the exception: its URL can contain the auth key.
        return "cannot_connect"
    return None


class ShellyCloud2ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Shelly Cloud 2."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            server = user_input[CONF_SERVER].strip()
            auth_key = user_input[CONF_AUTH_KEY].strip()
            raw_ids = user_input[CONF_DEVICE_IDS]

            device_ids = _parse_device_ids(raw_ids)

            if not server:
                errors["base"] = "invalid_server"
            elif not auth_key:
                errors["base"] = "invalid_auth"
            elif not device_ids:
                errors["base"] = "no_devices"
            else:
                return self.async_create_entry(
                    title=f"Shelly Cloud 2 ({server})",
                    data={
                        CONF_SERVER: server,
                        CONF_AUTH_KEY: auth_key,
                        CONF_DEVICE_IDS: device_ids,
                    },
                )

        defaults: dict[str, Any] = {}
        if user_input is not None:
            defaults = dict(user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=_build_schema(defaults),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]):
        """Start reauthentication after the API rejected the key."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ):
        """Ask for a new authorization key."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        server: str = entry.data[CONF_SERVER]

        if user_input is not None:
            server = user_input[CONF_SERVER].strip()
            auth_key = user_input[CONF_AUTH_KEY].strip()
            device_ids = entry.options.get(
                CONF_DEVICE_IDS, entry.data.get(CONF_DEVICE_IDS, [])
            )

            if not server:
                errors["base"] = "invalid_server"
            elif not auth_key:
                errors["base"] = "invalid_auth"
            elif error := await _validate_auth(
                self.hass, server, auth_key, device_ids
            ):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    title=f"Shelly Cloud 2 ({server})",
                    data_updates={CONF_SERVER: server, CONF_AUTH_KEY: auth_key},
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SERVER, default=server): str,
                    vol.Required(CONF_AUTH_KEY): str,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        """Return the options flow handler."""
        return ShellyCloud2OptionsFlow()


class ShellyCloud2OptionsFlow(config_entries.OptionsFlow):
    """Handle Shelly Cloud 2 options."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Manage the options for device IDs."""
        errors: dict[str, str] = {}

        current_ids: list[str] = self.config_entry.options.get(
            CONF_DEVICE_IDS,
            self.config_entry.data.get(CONF_DEVICE_IDS, []),
        )

        if user_input is not None:
            raw_ids = user_input[CONF_DEVICE_IDS]
            device_ids = _parse_device_ids(raw_ids)
            if not device_ids:
                errors["base"] = "no_devices"
            else:
                return self.async_create_entry(
                    title="",
                    data={CONF_DEVICE_IDS: device_ids},
                )

        data_schema = vol.Schema(
            {
                vol.Required(
                    CONF_DEVICE_IDS,
                    default=_device_ids_to_text(current_ids),
                ): str
            }
        )

        return self.async_show_form(
            step_id="init",
            data_schema=data_schema,
            errors=errors,
        )
