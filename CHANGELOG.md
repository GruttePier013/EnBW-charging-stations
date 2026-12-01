# Changelog

## 1.0.0
First release of the repository with a clean history. It contains everything the earlier 0.x development
versions could do.

### Features
- Search EnBW charging stations on a map (place or address, small typos in street names are corrected by the
  PDOK spellchecker) or add a station by its number; filter by connector type and minimum power.
- Every station is a device with the free charge points, one binary sensor per charge point, power,
  connectors, opening hours and a map sensor whose marker follows the availability.
- Refresh schedule per station (default *Never*), a *Refresh* button per station and for all stations, and
  the action `enbw_charging_stations.refresh` with an optional target.
- Refresh while a tracked person is in the zone of a station, per visit (interval, stop-after time,
  cooldown), optionally only while approaching. Walking, running and cycling (Companion app *Detected
  activity*) don't count for the zone.
- Events `enbw_charging_stations_charge_point_available` (manual refresh shows a charge point became free)
  and `enbw_charging_stations_person_in_zone`, plus an event entity per station.
- Error protection: back-off and pause per station, an API-wide pause on repeated errors or HTTP 429,
  spread-out API calls, and *Repairs* notices.
- Diagnostics that are safe to attach to a public issue (API key, persons and coordinates are masked).
- English and Dutch translations; entity names follow the Home Assistant language, entity ids are always
  English and start with `enbw_chargepoint_<station>_`.
- Releases are made with one click (*Actions → Make release*) and carry `enbw_charging_stations.zip` plus a
  SHA-256 checksum file; HACS installs the zip. CI runs HACS validation, hassfest, ruff and pytest.

### Upgrading
- **From 0.7.x:** update via HACS and restart Home Assistant. Settings, entities and history stay. If HACS
  cannot find the repository any more, remove it from HACS and add it again as a custom repository (the
  installed integration and its settings are not touched by that).
- **From 0.6 or older:** the integration domain changed to `enbw_charging_stations`, so Home Assistant sees a
  new integration: remove the old *EnBW Laadpalen* entry and the folder `custom_components/enbw_laadpalen`,
  install this version and add the integration again. Update automations that use the action
  `enbw_charging_stations.refresh` or the events `enbw_charging_stations_charge_point_available` and
  `enbw_charging_stations_person_in_zone`.
