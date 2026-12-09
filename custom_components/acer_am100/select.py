"""Select entities for Acer AM100 configuration controls."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AM100Runtime, build_device_info
from .const import CONF_ADDRESS, DOMAIN


LIGHT_OPTIONS: dict[str, int] = {
    "Alta intensità": 10,
    "Bassa intensità": 6,
    "Spenta": 0,
}

SOUND_OPTIONS: dict[str, int] = {
    "Muto": 0,
    "Molto insalubre (viola)": 2,
    "Insalubre (rosso)": 1,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up AM100 configuration selects."""
    runtime: AM100Runtime = hass.data[DOMAIN][entry.entry_id]
    address = entry.data[CONF_ADDRESS]
    async_add_entities(
        [
            AM100ConfigurationSelect(
                runtime,
                address,
                setting="light_level",
                icon="mdi:brightness-6",
                option_values=LIGHT_OPTIONS,
            ),
            AM100ConfigurationSelect(
                runtime,
                address,
                setting="sound_notification",
                icon="mdi:volume-high",
                option_values=SOUND_OPTIONS,
            ),
        ]
    )


class AM100ConfigurationSelect(SelectEntity):
    """Read and change one AM100 configuration value."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        runtime: AM100Runtime,
        address: str,
        *,
        setting: str,
        icon: str,
        option_values: dict[str, int],
    ) -> None:
        self.runtime = runtime
        self._setting = setting
        self._option_values = dict(option_values)
        self._value_options = {value: option for option, value in option_values.items()}
        self._attr_translation_key = setting
        self._attr_icon = icon
        self._attr_unique_id = f"{address.lower()}_{setting}"
        self._attr_device_info = build_device_info(address)

    @property
    def options(self) -> list[str]:
        """Return the values supported by the Acer application."""
        return list(self._option_values)

    @property
    def current_option(self) -> str | None:
        """Return the option decoded from the monitor's configuration."""
        value = self.runtime.config.get(self._setting)
        return self._value_options.get(value)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the raw value and the latest GATT read status."""
        return {
            "raw_value": self.runtime.config.get(self._setting),
            "config_status": self.runtime.config.get("status"),
            "last_update": self.runtime.config.get("last_update"),
            "config_error": self.runtime.config.get("error"),
        }

    async def async_select_option(self, option: str) -> None:
        """Write the selected option and verify it by reading the device back."""
        if option not in self._option_values:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="invalid_option",
                translation_placeholders={"option": option},
            )
        await self.runtime.async_write_setting(
            self._setting, self._option_values[option]
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to GATT configuration and advertisement updates."""
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.add_listener(self._handle_update))

    def _handle_update(self) -> None:
        self.async_write_ha_state()
