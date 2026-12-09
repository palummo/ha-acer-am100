"""Acer AM100 local BLE integration."""

from __future__ import annotations

import asyncio
import importlib
import logging
from datetime import datetime, timedelta, timezone
from time import monotonic
from typing import Any, Callable

from bleak import BleakClient
from bleak.exc import BleakCharacteristicNotFoundError
from bleak_retry_connector import establish_connection
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.event import async_track_time_interval

from .const import (
    BATTERY_LEVEL_CHARACTERISTIC_UUID,
    BATTERY_POLL_INTERVAL_SECONDS,
    CONFIG_CHARACTERISTIC_UUID,
    CONFIG_COMMANDS,
    CONFIG_PACKET_SIZE,
    CONFIG_READ_MIN_LENGTH,
    CONFIG_VALUE_OFFSETS,
    SLEEP_LUX_MAX,
    SLEEP_LUX_MIN,
    SLEEP_MODE_COMMAND,
    CONF_MIN_UPDATE_INTERVAL,
    DEFAULT_MIN_UPDATE_INTERVAL,
    DOMAIN,
    MANUFACTURER_ID_5211,
    MANUFACTURER_ID_5212,
)
from .parser import decode_advertisements

_LOGGER = logging.getLogger(__name__)


def build_device_info(address: str) -> DeviceInfo:
    """Return the shared device registry info for one AM100."""
    return DeviceInfo(
        identifiers={(DOMAIN, address.upper())},
        name="Acer AM100",
        manufacturer="Air Mentor",
        model="2353_R2",
    )


def build_sleep_mode_packet(
    enabled: bool,
    sensitivity: int,
    schedule: tuple[int, int, int, int],
    light_level: int,
    sound_notification: int,
    *,
    force_light_mode: bool = False,
    existing_mode: int = 0,
    now: datetime | None = None,
) -> bytes:
    """Build the AM100 ambient-light sleep command (Acer command 0x0E).

    The clock bytes follow the Acer app: current UTC hour and minute. The
    four schedule bytes are copied from the device read-back unchanged because
    this Home Assistant control does not manage or rewrite the timer feature.
    """
    if not SLEEP_LUX_MIN <= sensitivity <= SLEEP_LUX_MAX:
        raise ValueError(
            f"Sensibilità luminosa fuori intervallo ({SLEEP_LUX_MIN}-{SLEEP_LUX_MAX})"
        )
    if len(schedule) != 4:
        raise ValueError("La configurazione AM100 deve contenere quattro byte da preservare")
    preserved_settings = (int(light_level), int(sound_notification))
    if any(not 0 <= value <= 255 for value in preserved_settings):
        raise ValueError("I valori di luminosità o suono letti dall'AM100 non sono validi")
    if any(not 0 <= int(value) <= 255 for value in schedule):
        raise ValueError("I byte di configurazione AM100 da preservare non sono validi")
    start_hour, start_minute, end_hour, end_minute = (
        int(value) for value in schedule
    )

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.astimezone()
    current_utc = current.astimezone(timezone.utc)

    packet = bytearray(CONFIG_PACKET_SIZE)
    packet[0] = SLEEP_MODE_COMMAND
    packet[5] = sensitivity
    # The 0x0E sleep command also carries these existing settings. Omitting
    # them leaves the bytearray defaults (zero), which the AM100 interprets
    # as display off (byte 11) and sound mute (byte 13). Preserve read-back.
    packet[11] = preserved_settings[0]
    packet[13] = preserved_settings[1]
    # Java Calendar.getTimeInMillis()/1000/60 % 1440 in the Acer APK
    # is equivalent to taking the current UTC hour/minute.
    packet[8] = current_utc.hour
    packet[9] = current_utc.minute
    # Acer keeps the existing schedule bytes in the configuration packet even
    # when ambient-light mode is selected. Preserve them unchanged and mirror
    # the app's status nibble: 0 = disabled, 1 = enabled outside the stored
    # window, 2 = enabled inside it. The 0x10 bit selects lightByLux.
    start_tick = int(start_hour) * 60 + int(start_minute)
    end_tick = int(end_hour) * 60 + int(end_minute)
    now_tick = current_utc.hour * 60 + current_utc.minute
    if start_tick < end_tick:
        in_stored_window = start_tick <= now_tick < end_tick
    elif start_tick > end_tick:
        in_stored_window = now_tick >= start_tick or now_tick < end_tick
    else:
        in_stored_window = False

    status_nibble = 0
    if enabled:
        status_nibble = 2 if in_stored_window else 1
    existing_high = int(existing_mode) & 0xF0
    packet[14] = (0x10 if force_light_mode else existing_high) | status_nibble
    packet[15:19] = bytes(schedule)
    # writeBackSleepMode() sets beepMode false before issuing the command.
    packet[19] = 0
    return bytes(packet)


PLATFORMS: list[Platform] = [
    Platform.SENSOR, Platform.SELECT, Platform.SWITCH, Platform.NUMBER
]
_OBSOLETE_UNIQUE_ID_SUFFIXES = {
    "_co2_candidate",
    "_pm25_candidate",
    "_pm10_candidate",
    "_tvoc_candidate",
}


class AM100Runtime:
    """Keep the latest advertisements and the AM100 GATT configuration."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        min_update_interval: float = DEFAULT_MIN_UPDATE_INTERVAL,
    ) -> None:
        self.hass = hass
        self.address = address.upper()
        self.data: dict[str, Any] = {}
        self.config: dict[str, Any] = {
            "light_level": None,
            "sound_notification": None,
            "sleep_enabled": None,
            "sleep_by_lux": None,
            "sleep_lux": None,
            "sleep_schedule": None,
            "sleep_raw_mode": None,
            "status": "not yet read",
            "last_update": None,
            "raw": None,
        }
        self.gatt_lock = asyncio.Lock()
        self._listeners: set[Callable[[], None]] = set()
        self._min_update_interval = max(0.0, float(min_update_interval))
        self._last_listener_update = 0.0

    def _notify_listeners(self) -> None:
        for listener in tuple(self._listeners):
            listener()

    @callback
    def set_gatt_battery(self, level: int | None, status: str) -> None:
        """Store a read-only standard GATT Battery Level result."""
        self.data["battery_gatt_status"] = status
        if level is not None:
            self.data["battery_gatt"] = level
            self.data["battery"] = level
            self.data["battery_source"] = "GATT Battery Level (0x2A19)"
            self.data["battery_gatt_last_update"] = datetime.now(
                timezone.utc
            ).isoformat()
        elif self.data.get("battery_gatt") is None:
            # Keep the Acer advertisement value as a clearly-labelled fallback.
            self.data["battery"] = self.data.get("advertised_battery")
            self.data["battery_source"] = "Acer BLE advertisement (0x5211)"
        self._notify_listeners()

    @callback
    def set_config_status(self, status: str, error: str | None = None) -> None:
        """Publish the latest configuration-read/write status."""
        self.config["status"] = status
        if error is None:
            self.config.pop("error", None)
        else:
            self.config["error"] = error
        self._notify_listeners()

    @callback
    def update_config_from_ble(self, raw: bytes) -> bool:
        """Decode the two settings from the Acer configuration response."""
        if len(raw) < CONFIG_READ_MIN_LENGTH:
            self.set_config_status(
                f"response too short ({len(raw)} bytes)",
                "The BLE response does not contain all fields expected by the Acer app",
            )
            return False

        sleep_mode_byte = int(raw[14])
        self.config.update(
            {
                # These offsets are read by IOTAirMentorDevice$1$2 in the APK.
                "light_level": int(raw[11]),
                "sound_notification": int(raw[13]),
                # The Acer app decodes the low and high nibbles separately:
                # low nibble = enabled; high nibble = ambient-light mode.
                "sleep_enabled": bool(sleep_mode_byte & 0x0F),
                "sleep_by_lux": bool(sleep_mode_byte & 0xF0),
                "sleep_lux": int(raw[5]),
                # Keep the four values exactly as returned by the monitor.
                # They are not exposed as UI timers, but are preserved when
                # sending a subsequent ambient-light configuration command.
                "sleep_schedule": tuple(int(value) for value in raw[15:19]),
                "sleep_raw_mode": sleep_mode_byte,
                "status": "OK",
                "last_update": datetime.now(timezone.utc).isoformat(),
                "raw": bytes(raw).hex(" ").upper(),
            }
        )
        self.config.pop("error", None)
        self._notify_listeners()
        return True

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def update(self, manufacturer_data: dict[int, bytes], rssi: int | None) -> None:
        """Decode every advertisement, throttling only HA state publications."""
        decoded = decode_advertisements(
            manufacturer_data,
            rssi=rssi,
            previous=self.data,
        )
        if decoded is None:
            return
        self.data = decoded

        # Wait until one complete pair of manufacturer messages is available.
        if not decoded.get("raw_5211") or not decoded.get("raw_5212"):
            return

        now = monotonic()
        if (
            self._min_update_interval > 0
            and now - self._last_listener_update < self._min_update_interval
        ):
            return
        self._last_listener_update = now
        self._notify_listeners()

    async def async_write_setting(self, setting: str, value: int) -> None:
        """Write one Acer setting and verify it by reading the configuration."""
        if setting not in CONFIG_COMMANDS:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="setting_not_supported",
                translation_placeholders={"setting": setting},
            )

        command = CONFIG_COMMANDS[setting]
        value_offset = CONFIG_VALUE_OFFSETS[setting]

        async with self.gatt_lock:
            ble_device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if ble_device is None:
                self.set_config_status(
                    "BLE device unreachable",
                    "Home Assistant has no connected BLE device for this address",
                )
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="device_unreachable",
                )

            client = None
            try:
                client = await establish_connection(
                    BleakClient,
                    ble_device,
                    f"Acer AM100 {self.address}",
                    max_attempts=2,
                )
                # The monitor applies the whole configuration packet, so read the
                # current values first and preserve the other setting. Otherwise
                # writing one preference would reset the other (for example,
                # muting the sound alerts would also turn the display off).
                current_raw = await client.read_gatt_char(CONFIG_CHARACTERISTIC_UUID)
                if not self.update_config_from_ble(current_raw):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="config_response_incomplete",
                    )

                packet = bytearray(CONFIG_PACKET_SIZE)
                packet[0] = command
                light_level = self.config.get("light_level")
                sound_notification = self.config.get("sound_notification")
                if light_level is not None:
                    packet[11] = int(light_level)
                if sound_notification is not None:
                    packet[13] = int(sound_notification)
                packet[value_offset] = value
                # The app sets beepMode to false before writing these preferences.
                packet[19] = 0
                await client.write_gatt_char(
                    CONFIG_CHARACTERISTIC_UUID, bytes(packet), response=True
                )
                # Give the monitor a moment to apply the setting before read-back.
                await asyncio.sleep(0.2)
                raw = await client.read_gatt_char(CONFIG_CHARACTERISTIC_UUID)
                if not self.update_config_from_ble(raw):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="config_response_incomplete",
                    )

                actual = self.config.get(setting)
                if actual != value:
                    message = (
                        f"Requested {value}, but the monitor returned {actual}"
                    )
                    self.set_config_status("write verification failed", message)
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="setting_not_confirmed",
                        translation_placeholders={
                            "setting": setting,
                            "requested": value,
                            "actual": actual,
                        },
                    )
            except HomeAssistantError:
                raise
            except Exception as err:  # noqa: BLE001 - BLE backend errors vary
                self.set_config_status(
                    "error during write or read",
                    f"{type(err).__name__}: {err}",
                )
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="setting_write_failed",
                    translation_placeholders={"setting": setting},
                ) from err
            finally:
                if client is not None:
                    try:
                        await client.disconnect()
                    except Exception as err:  # noqa: BLE001
                        _LOGGER.debug("Error disconnecting from AM100: %s", err)

    async def async_write_sleep_settings(
        self,
        enabled: bool,
        sensitivity: int,
        *,
        force_light_mode: bool | None = None,
    ) -> None:
        """Write ambient-light sleep settings and verify the monitor read-back."""
        if not SLEEP_LUX_MIN <= int(sensitivity) <= SLEEP_LUX_MAX:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sensitivity_out_of_range",
                translation_placeholders={
                    "min": SLEEP_LUX_MIN,
                    "max": SLEEP_LUX_MAX,
                },
            )

        schedule = self.config.get("sleep_schedule")
        light_level = self.config.get("light_level")
        sound_notification = self.config.get("sound_notification")
        if (
            schedule is None
            or self.config.get("sleep_lux") is None
            or light_level is None
            or sound_notification is None
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="config_not_read",
            )

        existing_mode = int(self.config.get("sleep_raw_mode") or 0)
        target_by_lux = (
            bool(existing_mode & 0xF0)
            if force_light_mode is None
            else force_light_mode
        )

        try:
            packet = build_sleep_mode_packet(
                bool(enabled),
                int(sensitivity),
                tuple(schedule),
                int(light_level),
                int(sound_notification),
                force_light_mode=target_by_lux,
                existing_mode=existing_mode,
            )
        except (TypeError, ValueError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sleep_data_invalid",
            ) from err

        async with self.gatt_lock:
            ble_device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if ble_device is None:
                self.set_config_status(
                    "BLE device unreachable",
                    "Home Assistant has no connected BLE device for this address",
                )
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="device_unreachable",
                )

            client = None
            try:
                client = await establish_connection(
                    BleakClient,
                    ble_device,
                    f"Acer AM100 {self.address}",
                    max_attempts=2,
                )
                await client.write_gatt_char(
                    CONFIG_CHARACTERISTIC_UUID, packet, response=True
                )
                await asyncio.sleep(0.2)
                raw = await client.read_gatt_char(CONFIG_CHARACTERISTIC_UUID)
                if not self.update_config_from_ble(raw):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="config_response_incomplete",
                    )

                actual_enabled = self.config.get("sleep_enabled")
                actual_by_lux = self.config.get("sleep_by_lux")
                actual_sensitivity = self.config.get("sleep_lux")
                actual_light_level = self.config.get("light_level")
                actual_sound_notification = self.config.get("sound_notification")
                if (
                    actual_enabled != bool(enabled)
                    or actual_by_lux != target_by_lux
                    or actual_sensitivity != int(sensitivity)
                    or actual_light_level != int(light_level)
                    or actual_sound_notification != int(sound_notification)
                ):
                    message = (
                        "Monitor returned "
                        f"suspended={actual_enabled}, light_mode={actual_by_lux}, "
                        f"sensitivity={actual_sensitivity}, "
                        f"display_brightness={actual_light_level}, "
                        f"sound_alerts={actual_sound_notification}; requested "
                        f"suspended={bool(enabled)}, light_mode={target_by_lux}, "
                        f"sensitivity={int(sensitivity)}, "
                        f"display_brightness={int(light_level)}, "
                        f"sound_alerts={int(sound_notification)}"
                    )
                    self.set_config_status("sleep verification failed", message)
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="sleep_not_confirmed",
                        translation_placeholders={
                            "requested_suspended": bool(enabled),
                            "actual_suspended": actual_enabled,
                            "requested_light": target_by_lux,
                            "actual_light": actual_by_lux,
                            "requested_sensitivity": int(sensitivity),
                            "actual_sensitivity": actual_sensitivity,
                            "requested_light_level": int(light_level),
                            "actual_light_level": actual_light_level,
                            "requested_sound": int(sound_notification),
                            "actual_sound": actual_sound_notification,
                        },
                    )
            except HomeAssistantError:
                raise
            except Exception as err:  # noqa: BLE001 - BLE backend errors vary
                self.set_config_status(
                    "error during sleep write or read",
                    f"{type(err).__name__}: {err}",
                )
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="sleep_write_failed",
                ) from err
            finally:
                if client is not None:
                    try:
                        await client.disconnect()
                    except Exception as err:  # noqa: BLE001
                        _LOGGER.debug("Error disconnecting from AM100: %s", err)


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload integration when update-interval options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the AM100 from a config entry."""
    address = entry.data[CONF_ADDRESS].upper()
    min_update_interval = entry.options.get(
        CONF_MIN_UPDATE_INTERVAL, DEFAULT_MIN_UPDATE_INTERVAL
    )
    runtime = AM100Runtime(
        hass,
        address,
        min_update_interval
        if min_update_interval in (5.0, 10.0, 30.0, 60.0)
        else DEFAULT_MIN_UPDATE_INTERVAL,
    )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime

    async def _async_read_gatt_battery(*_: Any) -> None:
        """Read battery and AM100 settings over one shared GATT connection."""
        if runtime.gatt_lock.locked():
            return

        async with runtime.gatt_lock:
            ble_device = bluetooth.async_ble_device_from_address(
                hass, address, connectable=True
            )
            if ble_device is None:
                runtime.set_gatt_battery(None, "BLE device unreachable")
                runtime.set_config_status(
                    "BLE device unreachable",
                    "Unable to read the configuration characteristic",
                )
                return

            client = None
            try:
                client = await establish_connection(
                    BleakClient,
                    ble_device,
                    f"Acer AM100 {address}",
                    max_attempts=2,
                )
            except Exception as err:  # noqa: BLE001 - backend errors vary
                runtime.set_gatt_battery(
                    None, f"GATT connection failed: {type(err).__name__}"
                )
                runtime.set_config_status(
                    "GATT connection failed",
                    f"{type(err).__name__}: {err}",
                )
                return

            try:
                # Battery Level is optional; its absence must not prevent the
                # configuration characteristic from being read.
                try:
                    raw_level = await client.read_gatt_char(
                        BATTERY_LEVEL_CHARACTERISTIC_UUID
                    )
                    if len(raw_level) != 1:
                        raise ValueError(
                            f"Battery Level GATT: lunghezza inattesa ({len(raw_level)})"
                        )
                    level = int(raw_level[0])
                    if not 0 <= level <= 100:
                        raise ValueError(
                            f"Battery Level GATT fuori intervallo: {level}"
                        )
                    runtime.set_gatt_battery(
                        level, "OK - GATT 0x180F/0x2A19"
                    )
                    _LOGGER.debug("AM100 GATT battery level: %s%%", level)
                except BleakCharacteristicNotFoundError:
                    runtime.set_gatt_battery(
                        None,
                        "GATT battery service/characteristic not exposed (0x180F/0x2A19)",
                    )
                    _LOGGER.debug(
                        "AM100 does not expose the standard GATT Battery Level"
                    )
                except Exception as err:  # noqa: BLE001
                    runtime.set_gatt_battery(
                        None, f"GATT read failed: {type(err).__name__}"
                    )
                    _LOGGER.debug("Unable to read AM100 GATT battery: %s", err)

                try:
                    raw_config = await client.read_gatt_char(
                        CONFIG_CHARACTERISTIC_UUID
                    )
                    if not runtime.update_config_from_ble(raw_config):
                        _LOGGER.warning(
                            "AM100 returned a short configuration response (%s bytes)",
                            len(raw_config),
                        )
                except BleakCharacteristicNotFoundError:
                    runtime.set_config_status(
                        "configuration characteristic not available",
                        "Sensor_Config_UUID not exposed by the device",
                    )
                except Exception as err:  # noqa: BLE001
                    runtime.set_config_status(
                        "configuration read failed",
                        f"{type(err).__name__}: {err}",
                    )
                    _LOGGER.debug("Unable to read AM100 configuration: %s", err)
            finally:
                try:
                    await client.disconnect()
                except Exception as err:  # noqa: BLE001
                    _LOGGER.debug("Error disconnecting from AM100: %s", err)

    # The battery changes slowly: a brief read-only GATT connection every 15 min
    # avoids opening a connection for every advertisement.
    entry.async_on_unload(
        async_track_time_interval(
            hass,
            _async_read_gatt_battery,
            timedelta(seconds=BATTERY_POLL_INTERVAL_SECONDS),
        )
    )

    # Remove obsolete candidate entities introduced during early decoder tests.
    entity_registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        if any(entity.unique_id.endswith(suffix) for suffix in _OBSOLETE_UNIQUE_ID_SUFFIXES):
            entity_registry.async_remove(entity.entity_id)

    battery_first_read_started = False

    @callback
    def _advertisement_callback(
        service_info: bluetooth.BluetoothServiceInfoBleak,
        change: bluetooth.BluetoothChange,
    ) -> None:
        """Consume manufacturer advertisements without opening a GATT link."""
        manufacturer_data = service_info.manufacturer_data or {}
        if not any(
            company_id in manufacturer_data
            for company_id in (MANUFACTURER_ID_5211, MANUFACTURER_ID_5212)
        ):
            return
        runtime.update(manufacturer_data, service_info.rssi)
        nonlocal battery_first_read_started
        if not battery_first_read_started:
            battery_first_read_started = True
            hass.async_create_task(_async_read_gatt_battery())

    entry.async_on_unload(
        bluetooth.async_register_callback(
            hass,
            _advertisement_callback,
            {"address": address, "connectable": True},
            bluetooth.BluetoothScanningMode.PASSIVE,
        )
    )
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    # Pre-import platforms in executor to avoid the blocking import detector
    # seen with Home Assistant 2026.x / Python 3.14.
    for platform in PLATFORMS:
        await hass.async_add_executor_job(
            importlib.import_module, f"{__package__}.{platform.value}"
        )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload an AM100 entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
