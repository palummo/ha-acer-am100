![Acer Air Monitor AM100 Home Assistant Integration](docs/banner.jpeg)

# Acer Air Monitor AM100 for Home Assistant

Bring your **Acer Air Monitor AM100** back to life with full local control in Home Assistant.

Acer's official cloud service and companion app are no longer available, so the monitor's original smart features are effectively abandoned and there is no longer official software to control it.

This custom integration gives it a second life by communicating directly with the monitor over **Bluetooth Low Energy (BLE)** on your local network. Everything runs locally inside Home Assistant: no accounts, no mobile app, and no external servers.

The monitor is manufactured by Air Mentor and sold under the Acer brand.

> **Disclaimer:** This is an unofficial community project and is not affiliated with, endorsed, or supported by Acer or Air Mentor. Use at your own risk.

---

## Features

- **Air Quality Monitoring:** CO₂ equivalent, PM2.5, PM10, and VOC levels, plus an overall air quality rating and identification of the primary pollution source.
- **Environment Tracking:** Ambient temperature, relative humidity, and light level.
- **Device Health:** Battery level, power state, and individual sensor status diagnostics.
- **Local Controls:** Adjust display brightness, configure sound alerts, and manage the automatic "sleep in the dark" mode with customizable light sensitivity.
- **Easy Setup:** Automatic Bluetooth discovery, with manual setup via MAC address as a fallback.

---

## Requirements

- **Home Assistant** with the Bluetooth integration active.
- **Bluetooth Connectivity:** Either a built-in/USB Bluetooth adapter on your Home Assistant host or an **ESPHome Bluetooth Proxy** (recommended for better range and reliability). *Note: While passive proxies can read sensor data, an active Bluetooth connection is required to change device settings.*
- **HACS** (Home Assistant Community Store) for the recommended installation method.

### Setting up an ESPHome Bluetooth Proxy

If your Home Assistant server isn't within Bluetooth range of the monitor, the easiest solution is an inexpensive ESP32 board flashed as a **Bluetooth Proxy**. You don't need to write any code:

1. Grab a supported ESP32 board (such as an ESP32-DevKitC, M5Stack Atom Lite, or Olimex ESP32-POE).
2. Connect it to your computer via USB and open the official [ESPHome Bluetooth Proxy Installer](https://esphome.io/projects/?type=bluetooth) in Chrome or Edge.
3. Click **Connect**, follow the on-screen prompts to install the firmware, and connect it to your Wi-Fi.
4. Home Assistant will automatically discover the proxy—just click **Configure** to add it.

For more details, see the [official Home Assistant Bluetooth Proxy documentation](https://www.home-assistant.io/integrations/bluetooth/#remote-adapters-bluetooth-proxies).

---

## Installation

### Option 1: HACS (Recommended)

1. Open **HACS** in Home Assistant.
2. Click the three dots in the top-right corner and select **Custom repositories**.
3. Paste the URL of this repository (`https://github.com/palummo/ha-acer-am100`) and select **Integration** as the category.
4. Search for **Acer Air Monitor AM100** and click **Download**.
5. Restart Home Assistant.

### Option 2: Manual Installation

1. Download this repository and copy the `custom_components/acer_am100` folder into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.

---

## Configuration

1. Go to **Settings → Devices & Services**.
2. If your monitor is powered on and in range, Home Assistant should discover it automatically—click **Configure**.
3. Otherwise, click **+ Add Integration**, search for **Acer Air Monitor AM100**, and enter the device's Bluetooth MAC address manually.

*(Optional)* Open the integration's **Configure** menu to choose the update interval: the minimum time between updates published in Home Assistant (**5, 10, 30 or 60 seconds**). This does not change how often the device sends data.

---

## Exposed Entities

Entity states are translated into **English** and **Italian**. Additional metadata—such as status colors and hardware diagnostics—are exposed as entity attributes.

| Platform | Entities Provided |
| :--- | :--- |
| **Sensor** | CO₂ equivalent, PM2.5, PM10, VOCs, Air Quality, Main Pollution Source, Temperature, Humidity, Light, Battery, Sensor Status |
| **Select** | Display Brightness, Sound Alerts |
| **Switch** | Automatic Sleep in the Dark |
| **Number** | Sleep Light Sensitivity |

---

## Example Dashboard Layout

An example dashboard layout (`vertical-stack` with `grid` and `button-card` elements) is available in [`dashboards/acer_am100_card.yaml`](dashboards/acer_am100_card.yaml).

### Requirements
- Custom [`button-card`](https://github.com/custom-cards/button-card) frontend integration installed via HACS (*Frontend*).

### How to use it
- Make sure your `acer_am100` integration is set up and entities are available.
- Open your Home Assistant dashboard, select **Edit dashboard** → **Add card** → **Manual**, and paste the YAML from [`dashboards/acer_am100_card.yaml`](dashboards/acer_am100_card.yaml).
- Adjust the entity IDs if your device or entities use different names (for example, if you renamed the device or use a different Home Assistant language).
- Air quality and main pollution source sensors are auto-detected from the same device when `quality_entity` and `source_entity` are left empty; if auto-detection does not match your setup, set them manually under `variables` on the header card.

### Preview
![Example Dashboard Layout](docs/dashboard-layout.png)

---

## Good to Know

- **Active Connection for Controls:** Changing brightness, alerts, or sleep settings requires an active BLE connection. Make sure your Bluetooth adapter or ESPHome Proxy supports active connections and is reasonably close to the monitor.
- **Sleep Modes:** This integration manages the light-triggered sleep mode ("sleep in the dark"). It does not manage the hardware's internal time-based scheduled sleep.
- **Battery Reporting:** Battery percentage accuracy depends on what the monitor broadcasts over BLE; direct battery readings are prioritized whenever exposed by the firmware.

---

## License

This project is licensed under the **MIT License**. See the [`LICENSE`](LICENSE) file for details.
