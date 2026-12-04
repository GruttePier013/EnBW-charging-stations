# Changelog

## Unreleased
Documentation only; no change in behaviour.

### Changed
- **README and Dutch guide restructured:** features come first, followed by the map markers with their four
  pictures and an explanation (including a Map card example), before the table of contents.
- **Clearer about the data source:** the EnBW API is only the source. Every station on EnBW's charging-station
  map is supported, whatever the operator; a new section explains this, and that live status depends on the
  operator and that address search is Dutch.
- **API key steps:** step-by-step instructions for finding the key in the browser's developer tools.
- **Troubleshooting and FAQ:** entries for *Unknown* statuses, missing markers, "Is the API free to use?",
  and "Does a free charge point stay free?".

### Added
- **Disclaimer on the use of the EnBW data**, in both languages: unofficial and unaffiliated, no public
  terms or licence found for the API, personal and non-commercial use only, the key and the way you use it
  are your responsibility, EnBW can change or block the API at any time, keep the load low.

## 1.1.0
Calmer and more predictable API traffic, and better diagnosis.

### Changed
- **Every API call is spaced out**, also manual refreshes, *Refresh all*, the `refresh` action and the
  first refresh after a restart. Many stations form a queue instead of a burst of requests.
- **EnBW rate limits are respected by everything:** after an HTTP 429 no call is made at all until
  `Retry-After` has passed (now also understood as a date), not even by the *Refresh* button. A later
  success no longer cancels the wait. *Repairs* shows a separate *EnBW rate limit* notice, a button press
  or the `refresh` action shows how long to wait, and the last data stays visible.
- **Flapping API:** besides X errors in a row, X failed calls among the last 2·X also pause automatic
  calls, with a longer pause (plus a little random spread) each time it happens again.
- **One call per station:** refresh requests that overlap (schedule, zone entry, button, action) share
  one call. A button press during an automatic refresh still fires the *charge point available* event.
- **Paused stations recover by themselves:** they are retried every 60 minutes (not while the whole API is
  paused) and resume on success; the *Refresh* button still works immediately.
- **Unknown charge point statuses** still count as occupied, but each new one is logged once and listed
  under `unrecognized_statuses` in the diagnostics; charge points carry `status_recognized`.
  `OCCUPIED`, `CHARGING`, `RESERVED`, `BUSY` and `IN_USE` are recognised explicitly.
- **Proximity** reads the person positions once per state change and looks up each person's Companion
  app activity at most once, instead of once per station.
- The first refresh after setup runs in the background, so a long queue does not delay Home Assistant's
  startup; entities show *unknown* until their station has answered.
- Diagnostics show `recent_errors` and `rate_limited` for the API.

### Upgrading
Update via HACS and restart Home Assistant. Settings and entities stay. With many stations the *Refresh
all* action now takes about *number of stations × spacing* seconds.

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
