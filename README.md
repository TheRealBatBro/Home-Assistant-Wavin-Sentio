# Wavin Sentio Heating for Home Assistant

Control a Wavin Sentio underfloor heating controller from Home Assistant through the Wavin Sentio cloud (the same account you use in the Wavin Sentio app).

This is a from-scratch rewrite of [djerik/wavinsentio-ha](https://github.com/djerik/wavinsentio-ha). It uses its own domain (`wavin_sentio_heating`), so it can be installed next to the original without the two colliding.

## Requirements

- A Wavin Sentio controller connected to the internet (RJ45) and running v18 firmware or newer.
- The controller added to a Wavin Sentio account in the Wavin Sentio app.
- Home Assistant 2025.10 or newer.

## Installation

**HACS:** HACS → ⋮ → Custom repositories → add `https://github.com/TheRealBatBro/Home-Assistant-Wavin-Sentio` as an *Integration*, install **Wavin Sentio Heating**, then restart Home Assistant.

**Manual:** copy `custom_components/wavin_sentio_heating` into your `config/custom_components/` folder and restart.

Then go to **Settings → Devices & services → Add integration → Wavin Sentio Heating** and log in. If the account has more than one controller you choose which one to add. Add the integration again to add the others.

## What you get

The **controller** shows up as a device with:

| Entity | Notes |
|---|---|
| Standby (switch) | Puts the whole system in standby |
| Vacation (switch) | Controller-wide vacation mode |
| Vacation until (date/time) | When vacation mode ends |
| Outdoor temperature (sensor) | Only if an outdoor sensor is connected |
| Last heartbeat (diagnostic sensor) | When the controller last reported to the cloud |

Each **room** gets its own device, linked to the controller, with:

| Entity | Notes |
|---|---|
| Thermostat (climate) | Target temperature, presets *Eco / Comfort / Extra comfort / Vacation*, heat/cool mode, whether it's heating right now |
| Temperature, Floor temperature, Humidity (sensors) | Only the ones the room's thermostat actually measures |
| Dehumidifier state (diagnostic sensor) | Only on systems that report it |
| Thermostat lock (select) | Unlocked / Locked / Hotel mode |

Notes:

- **Heat/cool** applies to the whole controller, as in the app. The *Cool* option only appears if your controller is set up for cooling.
- The **Vacation** preset only works while vacation mode is on for the controller. Setting a temperature manually takes the room out of vacation.
- Nothing can be changed while the controller is in **standby**.
- The cloud is polled every 60 seconds. Your changes show up straight away.

## Changes from the original

- Fully async, using Home Assistant's own HTTP session instead of a synchronous library in a thread.
- Your changes are sent and confirmed before the state updates, which fixes the vacation switch having to be pressed twice (upstream #45) and changes that failed without any error.
- Wrong passwords are detected properly, and a real re-authentication dialog appears when the password changes.
- Room sensors for temperature, floor temperature and humidity (upstream #49/#50), dehumidifier state (#38), heat/cool switching (#51) and a thermostat lock.
- Preset temperatures with decimals (e.g. 21.5 °C) are no longer rounded down, so presets are recognised correctly.
- Unique IDs include the controller, so several controllers in one Home Assistant don't collide. The integration unloads cleanly and has diagnostics (with personal data redacted).

## Troubleshooting

Enable debug logging:

```yaml
logger:
  logs:
    custom_components.wavin_sentio_heating: debug
```

**Settings → Devices & services → Wavin Sentio Heating → ⋮ → Download diagnostics** gives you the raw data the cloud returns for your controller, with personal data redacted. It's useful when asking for support for fields that aren't exposed yet (e.g. supply/return water temperatures).

## Credits

Cloud protocol based on Tobias Laursen's MIT-licensed [wavinsentio](https://github.com/djerik/wavinsentio) library. See [NOTICE](NOTICE).
