"""Constants for the Acer AM100 BLE integration."""

from __future__ import annotations

from typing import Final

DOMAIN = "acer_am100"
CONF_ADDRESS = "address"
CONF_MIN_UPDATE_INTERVAL = "min_update_interval"
DEFAULT_ADDRESS = "AA:BB:CC:DD:EE:FF"
DEFAULT_MIN_UPDATE_INTERVAL = 30.0
UPDATE_INTERVAL_CHOICES = (5.0, 10.0, 30.0, 60.0)

MANUFACTURER_ID_5211 = 0x5211
MANUFACTURER_ID_5212 = 0x5212

# Standard Bluetooth Battery Service, probed read-only when the AM100 exposes it.
BATTERY_SERVICE_UUID = "0000180f-0000-1000-8000-00805f9b34fb"
BATTERY_LEVEL_CHARACTERISTIC_UUID = "00002a19-0000-1000-8000-00805f9b34fb"
BATTERY_POLL_INTERVAL_SECONDS = 900

# Acer AM100 configuration GATT service and characteristic, verified in the
# Acer Android application (IOTDevice static initializer).
CONFIG_SERVICE_UUID = "2dd62dfe-b55c-4d82-ac85-212f500b512e"
CONFIG_CHARACTERISTIC_UUID = "335a5025-1a3a-4a6c-9565-eb924b0d982f"
CONFIG_PACKET_SIZE = 20
CONFIG_READ_MIN_LENGTH = 19
SLEEP_MODE_COMMAND: Final = 0x0E
SLEEP_LUX_MIN: Final = 0
SLEEP_LUX_MAX: Final = 9

# The command byte also determines the position of the setting value:
# light command 0x0B -> byte 11; sound command 0x0D -> byte 13.
CONFIG_COMMANDS: Final = {
    "light_level": 0x0B,
    "sound_notification": 0x0D,
}
CONFIG_VALUE_OFFSETS: Final = {
    "light_level": 11,
    "sound_notification": 13,
}

SENSOR_STATE_NAMES = {
    0: "SENSOR_OFF",
    1: "WARNING_UP",
    2: "SENSOR_FAIL",
    3: "SENSOR_READY",
}
SENSOR_STATE_OPTIONS: Final = tuple(SENSOR_STATE_NAMES.values())

# Color indices and threshold arrays extracted from Acer AM100 application resources.
# For gas/particle values, boundaries are upper limits for each color band.
ACER_COLORS: Final = (
    ("Verde", "#5ECE24"),
    ("Giallo", "#E3C000"),
    ("Arancione", "#DB8D00"),
    ("Rosso", "#E02C1E"),
    ("Viola", "#7C008F"),
)

# IAQ app palette has a sixth entry that repeats the last (purple) color.
IAQ_BANDS = (
    (0, 50, "Buona", "Verde", "#5ECE24"),
    (51, 100, "Moderata", "Giallo", "#E3C000"),
    (101, 150, "Insalubre per gruppi sensibili", "Arancione", "#DB8D00"),
    (151, 200, "Insalubre", "Rosso", "#E02C1E"),
    (201, None, "Molto insalubre", "Viola", "#7C008F"),
)

# Acer standard_value_co2eq / standard_value_voc / standard_value_pm25 /
# standard_value_pm100 arrays. The final MAX entry is a sentinel, so the
# first four values after zero are the upper limits of the five color bands.
POLLUTANT_UPPER_LIMITS: Final = {
    "co2": (1123, 2016, 3600, 10800),
    "tvoc": (312, 560, 1000, 3000),
    "pm25": (15, 40, 65, 150),
    "pm10": (55, 155, 255, 355),
}

# For comfort parameters Acer provides one color per range, using lower bounds.
TEMPERATURE_LOWER_LIMITS: Final = (-60, 10, 15, 22, 28, 30, 35, 3000)
TEMPERATURE_COLORS: Final = (
    ACER_COLORS[3], ACER_COLORS[2], ACER_COLORS[1], ACER_COLORS[0],
    ACER_COLORS[1], ACER_COLORS[2], ACER_COLORS[3], ACER_COLORS[3],
)
HUMIDITY_LOWER_LIMITS: Final = (0, 20, 30, 40, 65, 80, 90, 100)
HUMIDITY_COLORS: Final = (
    ACER_COLORS[3], ACER_COLORS[2], ACER_COLORS[1], ACER_COLORS[0],
    ACER_COLORS[1], ACER_COLORS[2], ACER_COLORS[3], ACER_COLORS[4],
)

# ENUM state values are the quality labels only; the color is exposed
# separately through entity attributes.
AIR_QUALITY_OPTIONS = tuple(
    label for _, _, label, _, _ in IAQ_BANDS
)
