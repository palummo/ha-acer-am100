"""Decoder for Acer Air Monitor AM100 manufacturer advertisements."""

from __future__ import annotations

from datetime import datetime, timezone
from math import exp
from typing import Any

from .const import (
    IAQ_BANDS,
    MANUFACTURER_ID_5211,
    MANUFACTURER_ID_5212,
    SENSOR_STATE_NAMES,
)


def _u16_be(data: bytes, offset: int) -> int:
    """Read an unsigned big-endian 16-bit value."""
    return int.from_bytes(data[offset : offset + 2], byteorder="big", signed=False)


def _sensor_state(status_word: int, index: int) -> int:
    """Read one 2-bit sensor state from the packed status word."""
    return (status_word >> (index * 2)) & 0x03


def _iaq_band(value: int) -> tuple[str, str, str, str] | None:
    """Return IAQ label, color name, hex color and range label."""
    for lower, upper, label, color_name, color_hex in IAQ_BANDS:
        if value >= lower and (upper is None or value <= upper):
            range_label = f"> {lower - 1}" if upper is None else f"{lower}–{upper}"
            return label, color_name, color_hex, range_label
    return None


def decode_advertisements(
    manufacturer_data: dict[int, bytes],
    *,
    rssi: int | None = None,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Decode and combine the two alternating AM100 manufacturer payloads."""
    previous = dict(previous or {})
    packets = dict(previous.get("_packets", {}))

    for company_id in (MANUFACTURER_ID_5211, MANUFACTURER_ID_5212):
        payload = manufacturer_data.get(company_id)
        if payload is not None:
            packets[company_id] = company_id.to_bytes(2, byteorder="little") + bytes(payload)

    if MANUFACTURER_ID_5211 not in packets or MANUFACTURER_ID_5212 not in packets:
        if packets:
            previous["_packets"] = packets
            previous["rssi"] = rssi if rssi is not None else previous.get("rssi")
        return previous if packets else None

    packet_5211 = packets[MANUFACTURER_ID_5211]
    packet_5212 = packets[MANUFACTURER_ID_5212]
    if len(packet_5211) < 15 or len(packet_5212) < 10:
        previous["_packets"] = packets
        previous["decode_error"] = "Manufacturer payload too short"
        return previous

    status_word = _u16_be(packet_5211, 12)
    states = {
        "co2": _sensor_state(status_word, 0),
        "pm25": _sensor_state(status_word, 1),
        "pm10": _sensor_state(status_word, 2),
        "temperature": _sensor_state(status_word, 3),
        "humidity": _sensor_state(status_word, 4),
        "tvoc": _sensor_state(status_word, 5),
    }

    # 0x5211: CO2 equivalent, PM2.5, PM10, illuminance, status, battery.
    raw_co2eq = _u16_be(packet_5211, 2)
    raw_pm25 = _u16_be(packet_5211, 4)
    raw_pm10 = _u16_be(packet_5211, 6)
    lux = packet_5211[10]
    battery_byte = packet_5211[14]
    advertised_battery = battery_byte & 0x7F
    is_power_plug = bool(battery_byte & 0x80)

    # Prefer the standard GATT Battery Level characteristic if it has been
    # read successfully; otherwise retain the percentage from Acer's BLE data.
    gatt_battery = previous.get("battery_gatt")
    if isinstance(gatt_battery, int) and not isinstance(gatt_battery, bool):
        battery = gatt_battery
        battery_source = "GATT Battery Level (0x2A19)"
    else:
        battery = advertised_battery
        battery_source = "Annuncio BLE Acer (0x5211)"

    # 0x5212: TVOC (ppb), temperature/humidity encoding, IAQ.
    raw_tvoc = _u16_be(packet_5212, 2)
    raw_temperature = _u16_be(packet_5212, 4)
    base_temperature = (raw_temperature - 4000) * 0.01
    temperature = base_temperature - packet_5212[6] * 0.1
    humidity_factor = packet_5212[7]
    try:
        humidity_raw = (
            exp(17.62 * base_temperature / (243.12 + base_temperature))
            / exp(17.62 * temperature / (243.12 + temperature))
            * humidity_factor
        )
        humidity = round(humidity_raw)
    except (OverflowError, ZeroDivisionError):
        humidity_raw = None
        humidity = None
    if humidity is not None:
        humidity = max(0, min(100, humidity))

    raw_iaq = _u16_be(packet_5212, 8)
    band = _iaq_band(raw_iaq)
    if band is None:
        air_quality, air_quality_color_name, air_quality_color, air_quality_range = (
            None, None, None, None
        )
    else:
        air_quality, air_quality_color_name, air_quality_color, air_quality_range = band

    values = dict(previous)
    values.update(
        {
            "co2eq": raw_co2eq,
            "pm25": raw_pm25,
            "pm10": raw_pm10,
            "tvoc": raw_tvoc,
            "temperature": temperature,
            "humidity": humidity,
            "iaq": raw_iaq,
            "air_quality": air_quality,
            "air_quality_color_name": air_quality_color_name,
            "air_quality_color": air_quality_color,
            "air_quality_range": air_quality_range,
            "illuminance": lux,
            "battery": battery,
            "advertised_battery": advertised_battery,
            "battery_gatt": gatt_battery,
            "battery_source": battery_source,
            "battery_gatt_status": previous.get("battery_gatt_status", "non ancora verificata"),
            "battery_gatt_last_update": previous.get("battery_gatt_last_update"),
            "is_power_plug": is_power_plug,
            "sensor_states": {
                key: SENSOR_STATE_NAMES[state] for key, state in states.items()
            },
            "sensor_state_codes": states,
            "raw_co2eq": raw_co2eq,
            "raw_pm25": raw_pm25,
            "raw_pm10": raw_pm10,
            "raw_tvoc": raw_tvoc,
            "raw_temperature": raw_temperature,
            "raw_humidity": humidity_raw,
            "raw_iaq": raw_iaq,
            "raw_lux": lux,
            "raw_battery_byte": battery_byte,
            "raw_5211": packet_5211.hex(" ").upper(),
            "raw_5212": packet_5212.hex(" ").upper(),
            "rssi": rssi if rssi is not None else previous.get("rssi"),
            "last_seen": datetime.now(timezone.utc).isoformat(),
            "_packets": packets,
        }
    )
    values.pop("decode_error", None)
    return values
