"""Config flow for Acer AM100."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry, OptionsFlow
from homeassistant.core import callback
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.const import CONF_ADDRESS

from .const import (
    CONF_MIN_UPDATE_INTERVAL,
    DEFAULT_ADDRESS,
    DEFAULT_MIN_UPDATE_INTERVAL,
    DOMAIN,
    UPDATE_INTERVAL_CHOICES,
)

_ADDRESS_RE = re.compile(r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")


class AcerAM100ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for an AM100 device."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Allow adding the known AM100 by MAC address."""
        errors = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS].strip().upper()
            if not _ADDRESS_RE.match(address):
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Acer AM100",
                    data={CONF_ADDRESS: address},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_ADDRESS, default=DEFAULT_ADDRESS): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_bluetooth(self, discovery_info: BluetoothServiceInfoBleak):
        """Create an entry when an AM100 advertisement is discovered."""
        address = discovery_info.address.upper()
        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title="Acer AM100",
            data={CONF_ADDRESS: address},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow for update throttling."""
        return AcerAM100OptionsFlow()


class AcerAM100OptionsFlow(OptionsFlow):
    """Configure how often advertisement updates are published to HA."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Manage update interval options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current = self.config_entry.options.get(
            CONF_MIN_UPDATE_INTERVAL, DEFAULT_MIN_UPDATE_INTERVAL
        )
        if current not in UPDATE_INTERVAL_CHOICES:
            current = DEFAULT_MIN_UPDATE_INTERVAL
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_MIN_UPDATE_INTERVAL, default=current
                ): vol.In(UPDATE_INTERVAL_CHOICES),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
