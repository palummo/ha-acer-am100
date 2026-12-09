"""Number entities for Acer AM100 configuration controls."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AM100Runtime, build_device_info
from .const import (
    CONF_ADDRESS,
    DOMAIN,
    SLEEP_LUX_MAX,
    SLEEP_LUX_MIN,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the AM100 ambient-light sensitivity control."""
    runtime: AM100Runtime = hass.data[DOMAIN][entry.entry_id]
    address = entry.data[CONF_ADDRESS]
    async_add_entities([AM100SleepSensitivityNumber(runtime, address)])


class AM100SleepSensitivityNumber(NumberEntity):
    """Set the sensitivity level used by the AM100's ambient-light mode."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:brightness-5"
    _attr_translation_key = "sleep_light_sensitivity"
    _attr_native_min_value = SLEEP_LUX_MIN
    _attr_native_max_value = SLEEP_LUX_MAX
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, runtime: AM100Runtime, address: str) -> None:
        self.runtime = runtime
        self._attr_unique_id = f"{address.lower()}_sleep_light_sensitivity"
        self._attr_device_info = build_device_info(address)

    @property
    def available(self) -> bool:
        """Only become available after the device configuration was read."""
        value = self.runtime.config.get("sleep_lux")
        return (
            value is not None
            and SLEEP_LUX_MIN <= int(value) <= SLEEP_LUX_MAX
            and self.runtime.config.get("sleep_enabled") is not None
        )

    @property
    def native_value(self) -> float | None:
        """Return the sensitivity level read from the monitor."""
        value = self.runtime.config.get("sleep_lux")
        if value is None or not SLEEP_LUX_MIN <= int(value) <= SLEEP_LUX_MAX:
            return None
        return float(value)

    async def async_set_native_value(self, value: float) -> None:
        """Write sensitivity while preserving whether ambient sleep is active."""
        enabled = bool(self.runtime.config.get("sleep_enabled"))
        await self.runtime.async_write_sleep_settings(enabled, int(value))

    async def async_added_to_hass(self) -> None:
        """Subscribe to configuration updates."""
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.add_listener(self._handle_update))

    def _handle_update(self) -> None:
        self.async_write_ha_state()
