# Changelog

## 1.0.1

- **Privacy:** the diagnostics download no longer contains the home's coordinates, place id, the names given to the controller and rooms, or the controller's cloud id. Files downloaded with 1.0.0 do contain them, so don't share those.
- The *Dehumidifier state* sensor and the thermostat's `dehumidifier_state` attribute now say `off` instead of `DEHUMIDIFIER_STATE_OFF`. Automations or templates that compare with the old text need updating.
- Uses the climate and device functions that replace the ones Home Assistant stops supporting during 2027.
- Wavin Sentio Heating has its own icon.

## 1.0.0

- First version.
