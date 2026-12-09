# Acer Air Monitor AM100

Bring your **Acer Air Monitor AM100** back to life in Home Assistant with fully local Bluetooth control.

Acer's official cloud service and companion app are no longer available, so the monitor's original smart features are effectively abandoned. This integration brings them back by talking to the device directly over **Bluetooth Low Energy (BLE)**—no accounts, no mobile app, and no external servers.

### What you get
- **Air quality:** CO₂ equivalent, PM2.5, PM10, and VOC levels, plus an overall rating and main pollution source.
- **Environment:** Temperature, humidity, and ambient light level.
- **Device health:** Battery level, power state, and individual sensor status.
- **Controls:** Display brightness, sound alerts, and automatic "sleep in the dark" mode with sensitivity adjustment.

### Setup & Requirements
1. Install via **HACS** and restart Home Assistant.
2. Add the integration from **Settings → Devices & Services** (auto-discovered or via MAC address).
3. Requires a Bluetooth adapter or an [ESPHome Bluetooth Proxy](https://esphome.io/projects/?type=bluetooth) (an active connection is needed to change device settings).

An example Lovelace dashboard card is included in the repository.

> *Unofficial community project, not affiliated with Acer or Air Mentor.*
