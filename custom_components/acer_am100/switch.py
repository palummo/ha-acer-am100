"""Switch entities for Acer AM100 configuration controls."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AM100Runtime, build_device_info
from .const import CONF_ADDRESS, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the automatic ambient-light sleep switch."""
    runtime: AM100Runtime = hass.data[DOMAIN][entry.entry_id]
    address = entry.data[CONF_ADDRESS]
    async_add_entities([AM100AmbientSleepSwitch(runtime, address)])


class AM100AmbientSleepSwitch(SwitchEntity):
    """Enable or disable the AM100's own ambient-light sleep mode."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:weather-night"
    _attr_translation_key = "sleep_ambient_light"

    def __init__(self, runtime: AM100Runtime, address: str) -> None:
        self.runtime = runtime
        self._attr_unique_id = f"{address.lower()}_sleep_ambient_light"
        self._attr_device_info = build_device_info(address)

    @property
    def available(self) -> bool:
        """Only become available after the monitor configuration was read."""
        return (
            self.runtime.config.get("sleep_enabled") is not None
            and self.runtime.config.get("sleep_by_lux") is not None
            and self.runtime.config.get("sleep_lux") is not None
        )

    @property
    def is_on(self) -> bool:
        """Report ON only when suspension is enabled in ambient-light mode."""
        return bool(
            self.runtime.config.get("sleep_enabled")
            and self.runtime.config.get("sleep_by_lux")
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the mode and raw byte for diagnostics."""
        return {
            "light_mode_active": self.runtime.config.get("sleep_by_lux"),
            "mode_byte": self.runtime.config.get("sleep_raw_mode"),
            "light_sensitivity": self.runtime.config.get("sleep_lux"),
            "config_status": self.runtime.config.get("status"),
            "last_update": self.runtime.config.get("last_update"),
            "config_error": self.runtime.config.get("error"),
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable automatic suspension based on the AM100 light sensor."""
        sensitivity = self.runtime.config.get("sleep_lux")
        if sensitivity is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sensitivity_not_read",
            )
        await self.runtime.async_write_sleep_settings(
            True, int(sensitivity), force_light_mode=True
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable automatic ambient-light suspension on the AM100."""
        sensitivity = self.runtime.config.get("sleep_lux")
        if sensitivity is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sensitivity_not_read",
            )
        await self.runtime.async_write_sleep_settings(False, int(sensitivity))

    async def async_added_to_hass(self) -> None:
        """Subscribe to configuration updates."""
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.add_listener(self._handle_update))

    def _handle_update(self) -> None:
        self.async_write_ha_state()
