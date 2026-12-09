"""Sensors for the Acer AM100."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from itertools import combinations
from math import isfinite
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import LIGHT_LUX, PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.dt import parse_datetime

from . import AM100Runtime, build_device_info
from .const import (
    ACER_COLORS,
    AIR_QUALITY_OPTIONS,
    CONF_ADDRESS,
    DOMAIN,
    HUMIDITY_COLORS,
    HUMIDITY_LOWER_LIMITS,
    POLLUTANT_UPPER_LIMITS,
    SENSOR_STATE_OPTIONS,
    TEMPERATURE_COLORS,
    TEMPERATURE_LOWER_LIMITS,
)


@dataclass(frozen=True, kw_only=True)
class AM100SensorDescription(SensorEntityDescription):
    """Describe an AM100 sensor."""

    value_key: str
    sensor_state_key: str | None = None


POLLUTANT_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("co2", "co2eq", "CO₂eq"),
    ("tvoc", "tvoc", "TVOC"),
    ("pm25", "pm25", "PM2.5"),
    ("pm10", "pm10", "PM10"),
)

_MAJOR_POLLUTANT_TOKENS = tuple(
    "_".join(data_key for _, data_key, _ in group)
    for size in range(1, len(POLLUTANT_SOURCES) + 1)
    for group in combinations(POLLUTANT_SOURCES, size)
)
MAJOR_POLLUTANT_OPTIONS: tuple[str, ...] = (
    "not_needed",
    "none_above_green",
    *_MAJOR_POLLUTANT_TOKENS,
)


def _pollutant_color_index(key: str, value: Any) -> int | None:
    """Return the Acer severity index for a pollutant measurement."""
    if (
        key not in POLLUTANT_UPPER_LIMITS
        or isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
    ):
        return None

    limits = POLLUTANT_UPPER_LIMITS[key]
    index = 0
    while index < len(limits) and value > limits[index]:
        index += 1
    return min(index, len(ACER_COLORS) - 1)


def _major_pollutant_info(data: dict[str, Any]) -> dict[str, Any]:
    """Find the pollutant(s) in the worst Acer color band when IAQ is poor."""
    iaq = data.get("iaq")
    if (
        isinstance(iaq, bool)
        or not isinstance(iaq, (int, float))
        or not isfinite(iaq)
    ):
        return {
            "state": None,
            "pollution_sources": [],
            "source_count": 0,
            "analysis_status": "iaq_data_unavailable",
        }

    # Acer's Good and Moderate IAQ bands do not need a source indication.
    if iaq <= 100:
        return {
            "state": "not_needed",
            "pollution_sources": [],
            "source_count": 0,
            "analysis_status": "not_needed",
            "min_iaq_threshold": 101,
        }

    measured: list[tuple[int, str, str, Any, dict[str, str]]] = []
    for key, data_key, label in POLLUTANT_SOURCES:
        value = data.get(data_key)
        severity = _pollutant_color_index(key, value)
        if severity is None:
            continue
        color = _color_attributes(key, value)
        if color is not None:
            measured.append((severity, label, data_key, value, color))

    if not measured:
        return {
            "state": None,
            "pollution_sources": [],
            "source_count": 0,
            "analysis_status": "pollutant_data_unavailable",
        }

    worst_severity = max(item[0] for item in measured)
    worst_items = [item for item in measured if item[0] == worst_severity]
    worst_color_name, worst_color_hex = ACER_COLORS[worst_severity]

    # A green result is not reported as a pollution source, even if it is the
    # highest band among the available pollutant readings.
    if worst_severity == 0:
        state = "none_above_green"
        selected_labels: list[str] = []
        status = "no_parameter_above_green"
    else:
        selected_labels = [item[1] for item in worst_items]
        state = "_".join(item[2] for item in worst_items)
        status = "source_identified"

    details = {
        item[1]: {
            "value": item[3],
            "band": item[4]["threshold_band"],
            "color": item[4]["color"],
            "color_code": item[4]["color_code"],
        }
        for item in measured
    }

    return {
        "state": state,
        "pollution_sources": selected_labels,
        "source_count": len(selected_labels),
        "analysis_status": status,
        "worst_band": worst_color_name,
        "color_code": worst_color_hex,
        "pollutant_details": details,
        "criterion": "Parameters in the most severe Acer band among CO₂eq, TVOC, PM2.5 and PM10; all are reported when tied.",
    }


def _color_attributes(key: str, value: Any) -> dict[str, str] | None:
    """Return Acer threshold color attributes for a numeric measurement."""
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
    ):
        return None

    if key in POLLUTANT_UPPER_LIMITS:
        index = _pollutant_color_index(key, value)
        if index is None:
            return None
        limits = POLLUTANT_UPPER_LIMITS[key]
        if index == 0:
            band = f"0–{limits[0]}"
        elif index < len(limits):
            band = f"{limits[index - 1] + 1}–{limits[index]}"
        else:
            band = f"> {limits[-1]}"

    elif key in {"temperature", "humidity"}:
        if key == "temperature":
            limits = TEMPERATURE_LOWER_LIMITS
            colors = TEMPERATURE_COLORS
        else:
            limits = HUMIDITY_LOWER_LIMITS
            colors = HUMIDITY_COLORS
        index = min(max(bisect_right(limits, value) - 1, 0), len(colors) - 1)
        lower = limits[index]
        upper = limits[index + 1] if index + 1 < len(limits) else None
        band = f"{lower}–<{upper}" if upper is not None else f">={lower}"
        color_name, color_hex = colors[index]
        return {
            "color": color_name,
            "color_code": color_hex,
            "threshold_band": band,
            "threshold_source": "Acer AM100 resources",
        }

    else:
        return None

    color_name, color_hex = ACER_COLORS[index]
    return {
        "color": color_name,
        "color_code": color_hex,
        "threshold_band": band,
        "threshold_source": "Acer AM100 resources",
    }


SENSORS: tuple[AM100SensorDescription, ...] = (
    AM100SensorDescription(
        key="co2",
        translation_key="co2",
        value_key="co2eq",
        native_unit_of_measurement="ppm",
        icon="mdi:molecule-co2",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    AM100SensorDescription(
        key="pm25",
        translation_key="pm25",
        value_key="pm25",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement="µg/m³",
        icon="mdi:blur",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    AM100SensorDescription(
        key="pm10",
        translation_key="pm10",
        value_key="pm10",
        device_class=SensorDeviceClass.PM10,
        native_unit_of_measurement="µg/m³",
        icon="mdi:blur",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    AM100SensorDescription(
        key="tvoc",
        translation_key="tvoc",
        value_key="tvoc",
        # Keep as a plain ppb measurement: the VOC-parts device class can
        # trigger unit normalization that makes small ppb values display as 0.
        native_unit_of_measurement="ppb",
        icon="mdi:chemical-weapon",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    ),
    AM100SensorDescription(
        key="iaq",
        translation_key="iaq",
        value_key="iaq",
        device_class=SensorDeviceClass.AQI,
        icon="mdi:air-filter",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    AM100SensorDescription(
        key="air_quality",
        translation_key="air_quality",
        value_key="air_quality",
        device_class=SensorDeviceClass.ENUM,
        icon="mdi:palette",
    ),
    AM100SensorDescription(
        key="major_pollutant",
        translation_key="major_pollutant",
        value_key="",
        device_class=SensorDeviceClass.ENUM,
        icon="mdi:alert-decagram-outline",
    ),
    AM100SensorDescription(
        key="temperature",
        translation_key="temperature",
        value_key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    AM100SensorDescription(
        key="humidity",
        translation_key="humidity",
        value_key="humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    AM100SensorDescription(
        key="illuminance",
        translation_key="illuminance",
        value_key="illuminance",
        device_class=SensorDeviceClass.ILLUMINANCE,
        native_unit_of_measurement=LIGHT_LUX,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    AM100SensorDescription(
        key="last_update",
        translation_key="last_update",
        value_key="last_seen",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock-check-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    AM100SensorDescription(
        key="battery",
        translation_key="battery",
        value_key="battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    AM100SensorDescription(
        key="co2_state",
        translation_key="co2_state",
        value_key="",
        device_class=SensorDeviceClass.ENUM,
        icon="mdi:check-network-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        sensor_state_key="co2",
    ),
    AM100SensorDescription(
        key="pm25_state",
        translation_key="pm25_state",
        value_key="",
        device_class=SensorDeviceClass.ENUM,
        icon="mdi:check-network-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        sensor_state_key="pm25",
    ),
    AM100SensorDescription(
        key="pm10_state",
        translation_key="pm10_state",
        value_key="",
        device_class=SensorDeviceClass.ENUM,
        icon="mdi:check-network-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        sensor_state_key="pm10",
    ),
    AM100SensorDescription(
        key="tvoc_state",
        translation_key="tvoc_state",
        value_key="",
        device_class=SensorDeviceClass.ENUM,
        icon="mdi:check-network-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        sensor_state_key="tvoc",
    ),
    AM100SensorDescription(
        key="temperature_state",
        translation_key="temperature_state",
        value_key="",
        device_class=SensorDeviceClass.ENUM,
        icon="mdi:check-network-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        sensor_state_key="temperature",
    ),
    AM100SensorDescription(
        key="humidity_state",
        translation_key="humidity_state",
        value_key="",
        device_class=SensorDeviceClass.ENUM,
        icon="mdi:check-network-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        sensor_state_key="humidity",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up AM100 sensors."""
    runtime: AM100Runtime = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        AM100Sensor(runtime, entry.data[CONF_ADDRESS], description)
        for description in SENSORS
    )


class AM100Sensor(SensorEntity):
    """Represent one decoded AM100 value."""

    entity_description: AM100SensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        runtime: AM100Runtime,
        address: str,
        description: AM100SensorDescription,
    ) -> None:
        self.runtime = runtime
        self.entity_description = description
        self._attr_unique_id = f"{address.lower()}_{description.key}"
        self._attr_device_info = build_device_info(address)

    @property
    def options(self) -> list[str] | None:
        """Return supported values for enum sensors."""
        if self.entity_description.key == "air_quality":
            return list(AIR_QUALITY_OPTIONS)
        if self.entity_description.key == "major_pollutant":
            return list(MAJOR_POLLUTANT_OPTIONS)
        if self.entity_description.sensor_state_key is not None:
            return list(SENSOR_STATE_OPTIONS)
        return None

    @property
    def native_value(self) -> int | float | str | None:
        """Return the latest decoded measurement or diagnostic state."""
        data: dict[str, Any] = self.runtime.data
        if not data.get("raw_5211") or not data.get("raw_5212"):
            return None
        if self.entity_description.sensor_state_key is not None:
            states = data.get("sensor_states", {})
            return states.get(self.entity_description.sensor_state_key)
        value = data.get(self.entity_description.value_key)
        if self.entity_description.key == "last_update":
            return parse_datetime(value) if isinstance(value, str) else None
        if self.entity_description.key == "major_pollutant":
            return _major_pollutant_info(data)["state"]
        # For ENUM sensors, native_value must exactly match one of options.
        # The color is available separately in extra_state_attributes.
        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose quality colors and sensor health diagnostics."""
        data = self.runtime.data
        if not data:
            return {}

        attributes: dict[str, Any] = {}
        if self.entity_description.key == "last_update":
            # Shared health diagnostics live on a single entity to avoid
            # rewriting the same data on every sensor state update.
            attributes.update(
                {
                    "sensor_states": data.get("sensor_states"),
                    "rssi": data.get("rssi"),
                    "last_packet": data.get("last_seen"),
                    "power_connected": data.get("is_power_plug"),
                }
            )
        if self.entity_description.sensor_state_key is not None:
            attributes["sensor"] = self.entity_description.sensor_state_key
        if self.entity_description.key == "major_pollutant":
            attributes.update(
                {
                    key: value
                    for key, value in _major_pollutant_info(data).items()
                    if key != "state"
                }
            )
        if self.entity_description.key in {"iaq", "air_quality"}:
            attributes.update(
                {
                    "iaq_index": data.get("iaq"),
                    "color": data.get("air_quality_color_name"),
                    "color_code": data.get("air_quality_color"),
                    "iaq_band": data.get("air_quality_range"),
                }
            )
        else:
            quality = _color_attributes(
                self.entity_description.key,
                data.get(self.entity_description.value_key),
            )
            if quality is not None:
                attributes.update(quality)
        if self.entity_description.key == "tvoc":
            attributes["raw_ppb"] = data.get("raw_tvoc")
        if self.entity_description.key == "co2":
            attributes["measurement_type"] = "CO2 equivalent, not measured CO2"
        if self.entity_description.key == "battery":
            attributes.update(
                {
                    "raw_battery_byte": data.get("raw_battery_byte"),
                    "advertised_battery_percent": data.get("advertised_battery"),
                    "percent_source": data.get("battery_source"),
                    "gatt_battery_status": data.get("battery_gatt_status"),
                    "gatt_last_update": data.get("battery_gatt_last_update"),
                }
            )
        return attributes

    async def async_added_to_hass(self) -> None:
        """Subscribe to decoded advertisement updates."""
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.add_listener(self._handle_update))

    def _handle_update(self) -> None:
        self.async_write_ha_state()
