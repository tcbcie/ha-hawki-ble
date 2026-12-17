# <img src="icon.png" width="40" alt=""> Magnus HAWKi (local Bluetooth)

A Home Assistant integration for the **Magnus HAWKi** radar heating-oil tank monitor. It reads the monitor directly from its Bluetooth broadcasts, so it needs no Magnus account, cloud or HAWKi Gateway, and works offline.

> [!IMPORTANT]
> This is an **unofficial** community project. It is not made, endorsed or supported by Magnus Monitors. The broadcast format was reverse-engineered, and a firmware update from Magnus could change it. Keep the Magnus app as your reference for important decisions such as ordering oil.

> [!NOTE]
> **Beta.** Level, litres, usage and delivery detection are new. Please compare them with the Magnus app and [report differences](https://github.com/tcbcie/ha-hawki-ble/issues).

## Install

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=tcbcie&repository=ha-hawki-ble&category=integration)

1. Click the button above, or in Home Assistant go to **Settings → Marketplace**, choose **Add from link**, and enter `https://github.com/tcbcie/ha-hawki-ble` with the type **Integration**.
2. Install it, then restart Home Assistant.
3. An activated HAWKi in Bluetooth range is discovered automatically: **Settings → Devices & services → Discovered → Add**. Choose your tank shape and enter its dimensions, or choose **Simple** to start with just the distance.

Manual install: copy `custom_components/hawki_ble` into your `config/custom_components/` folder and restart.

## Requirements


- **Home Assistant 2026.12 or newer** with the Bluetooth integration set up.
- **A Bluetooth receiver within range of the tank.** Any Home Assistant Bluetooth receiver works:
  - the Home Assistant machine's own Bluetooth adapter (built-in or USB), or
  - an ESPHome Bluetooth proxy.

  **A proxy is not required.** It is just the usual way to reach a tank that is too far from the Home Assistant machine. Readings only need the receiver to *listen*, which every receiver can do.
- **For the "Read firmware fingerprint" button only**, the receiver must be able to *connect*. A local adapter can. An ESPHome proxy needs `bluetooth_proxy: active: true`.
- The HAWKi must be **activated** (magnet swipe or set up in the Magnus app). Until it takes its first measurement it broadcasts placeholders, and the Status shows *Waiting for first reading*.

Bluetooth range is typically 10-50 m, less through walls. If setup says no HAWKi was found, check **Settings → Bluetooth** (or the ESPHome proxy logs) to see whether any receiver hears a device starting `Magnus-`.

## How it works

The HAWKi measures about once an hour and repeats that reading in every Bluetooth broadcast. The integration only listens. It never connects for readings, so the monitor's battery and the Magnus app are unaffected. The only connection is the optional fingerprint button, which takes a few seconds and is read-only.

The broadcast format is reverse-engineered (decoder ported from the open-source hawki-pico project). It is **not an official Magnus API**. A firmware update could change it, and the integration raises a Repairs notice if the firmware changes.

## Entities

| Entity | Notes |
|---|---|
| Status | OK / Not seeing the oil / Nearly empty / Waiting for first reading / Sensor error |
| Oil remaining (L), Level (%) | Need the tank shape and dimensions (Configure) |
| Daily usage, Days to empty | Calculated from the last 14 days. They appear after about 2 days of readings. |
| Low oil | On at or below the threshold you set (default 25 %) |
| Delivery | Event that fires when the level jumps up, with litres before, after and added |
| Last reading | When Home Assistant received the latest measurement (kept across restarts) |
| Battery, Battery low | Battery low turns on at 2.78 V, before the Magnus app calls the battery bad (2.74 V) |
| Distance to oil, Oil depth, Temperature, Firmware fingerprint, … | Diagnostics |

## Tank setup

**Configure** asks for the tank shape (rectangular, upright cylinder, horizontal cylinder, or simple depth + capacity), then its inside dimensions in mm:

- **Outlet height**: oil below the outlet pipe isn't counted.
- **Sensor offset**: how far the sensor sits above the top of the tank's inside.

It then shows the calculated usable capacity so you can compare it with the Magnus app.

## Notifications

The integration includes a blueprint, **HAWKi oil tank alerts**, for low oil, deliveries, a low monitor battery, the monitor not seeing the oil, and firmware changes. Import it with:

[![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Ftcbcie%2Fha-hawki-ble%2Fblob%2Fmain%2Fcustom_components%2Fhawki_ble%2Fblueprints%2Fhawki_alerts.yaml)

## Troubleshooting

- **Settings → Devices & services → Magnus HAWKi → ⋮ → Download diagnostics** gives the last raw broadcast, which receiver heard it, the decoded values and the reading history. Attach it to an issue. It contains no account data, but it does include the monitor's Bluetooth address.
- **Status "Not seeing the oil"**: the radar has no echo. Check that the monitor is seated level on the tank, with a clear view of the oil.
- **Status "Waiting for first reading"**: the monitor was just activated or had its battery changed. Wait up to an hour.

## Credits

- Advertisement decoding ported from [hawki-pico](https://github.com/Stu1983/hawki-pico) by Stu1983 (MIT).
- Magnus and HAWKi are trademarks of their owner. They are used here only to say which device this works with.

## Licence

MIT. See [LICENSE](LICENSE). The ported decoder's original MIT notice is in [THIRD_PARTY_LICENSES.md](custom_components/hawki_ble/THIRD_PARTY_LICENSES.md).
