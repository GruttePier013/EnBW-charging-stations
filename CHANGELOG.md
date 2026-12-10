# Changelog

## Unreleased

### Changed
- README and Dutch guide: a tagline and a *tip* block at the top that explain what sets the integration apart
  (refreshing when you come near instead of constant polling, since-when, operator, repair notices, privacy).

### Fixed
- The *Test* workflow failed on `pytest --verbose`: the privacy test for the debug log also read Home Assistant's own
  debug lines. It now checks only the integration's log lines. No change in behaviour.

## 1.4.0
Privacy: who is near a station no longer ends up in the database, persons are opt-in and diagnostics no longer reveal where you live.

### Added
- **Event entity *Zone activity*** per station, with the types `person_entered`, `person_left`,
  `visit_started` and `visit_ended`. Attributes `person`, `entity_id`, `distance_m` (rounded), `activity`
  and `in_zone` are kept out of the recorder; use them from the trigger. See *Zone events* in the README.

### Changed
- **Persons are opt-in.** Only the persons selected under *Tracked persons* are followed; nobody selected
  means no zone refreshing and no *Zone activity* entity (it was: nobody selected = everyone).
- **Diagnostics hide what pins down a station:** name, address, station and EVSE ids and the distance from
  home. Stations are shown as `station_1`, `station_2`, …
- **The debug log no longer names persons,** only how many are in the zone.

### Removed
- **The *Persons nearby* sensor.** Its state history was a location history. The old entity is removed
  from the entity registry.
- **The `enbw_charging_stations_person_in_zone` bus event,** replaced by the zone event entity (the recorder
  stores bus events including their data).
- **`persons` in the `charge_point_available` / `charge_point_occupied` events.**

## 1.3.0
Events now work with sporadic refreshing: they fire at every refresh and carry EnBW's time of the change. The entity set is slimmer: duplicates are disabled by default.

### Added
- **`charge_point_occupied` event** next to `charge_point_available`; the event entity (now *Charge point
  changed*) mirrors both.
- **`changed_at` and `previous_status` in the event data.** `changed_at` is EnBW's time of the change.
- **Sensor *Last status change*** per station: the newest status change of any charge point, so a station
  always has a value to show.

### Removed
- **The *Person distance* sensor.** The distance to the nearest person stays in the diagnostics download.
  The old entity is removed from the entity registry.

### Changed
- **Disabled by default (new installations only):** *Available charge points*, *Availability (visual)*,
  the binary *Availability*, *Location code* and *Fetched charge points*. They repeat the map sensor and
  the charge points. Existing entities stay enabled; turn them off under *Entities* if you don't use them.
- **New stations are named without postcode and country** ("Main Street 14, Exampletown"), so entity IDs
  get shorter. Stations added earlier keep their name and IDs.
- **Events fire at every refresh,** not only at a manual one (the first refresh after loading never
  fires). A change is recognised by the status, or by EnBW's change time when the status looks the same
  (free, taken and freed again between two refreshes). If you relied on events not firing at
  automatic refreshes, check your automations.
- **The event entity is unavailable while nobody is in the zone,** unless a refresh schedule is set,
  because data is then only fetched at a manual refresh. The bus events fire either way.
- The event entity is renamed *Charge point changed* (was *Charge point available*).

## 1.2.1
Hotfix: `status_changed_at` was empty on most charge points.

### Fixed
- **`status_changed_at` now uses the time EnBW reports.** Every charge point in the EnBW answer carries
  `state.updatedAt` (the moment it got its current status); that is now the source. Before, the attribute
  stayed empty until a refresh happened to see a change, and again after a restart when the status had
  changed in the meantime. Without that field the old behaviour (moment a refresh first saw the change,
  restored after a restart) remains as a fallback.

## 1.2.0
A station that EnBW no longer knows, or a moved API, is now reported clearly; every station shows its
operator, every charge point shows since when its status holds, and the documentation was rewritten.

### Added
- **Repair notice and log warning for a vanished station.** When EnBW answers *not found* (HTTP 404) for one
  station while the rest of the API works, *Repairs* shows **Station no longer known to EnBW** and the log
  gets one warning. The station was probably re-registered under a new number: remove it and add it again.
  The notice disappears when EnBW knows the station again.
- **Repair notice and log warning for a moved or changed API.** When the area search answers *not found* as
  well, one notice **EnBW API changed or moved** is shown instead of a notice per station. One extra area
  search tells the two cases apart and is shared by all stations for a few minutes. If that check fails, the
  problem is handled like any other error. The diagnostics show `gone` per station and `api_moved`.
- **Operator.** A diagnostic *Operator* sensor and the attributes `operator` and `operator_id` on the map
  sensor. The name is shown when EnBW sends one; the code (for example `DE*ENB`) comes from the EVSE ids.
- **`status_changed_at` per charge point:** when a refresh first saw the charge point in its current status.
  It is empty until a change has been seen, and it is restored after a restart while the status is the same.
- **Busy areas:** grouped entries in a station search (entries without a station number) are resolved by
  searching smaller parts of the area, with at most 12 extra requests, instead of being dropped silently.
- **`SECURITY.md`** and a **Privacy and security** section in both guides: what is sent where (EnBW and the
  Dutch PDOK address service, no telemetry), what is stored and what the diagnostics mask.

### Changed
- A paused station that EnBW does not know, or any station while the API has moved, no longer gets the
  generic *Station paused* notice next to the clearer one.
- **README and Dutch guide restructured:** features first, then the map markers with their four pictures and
  an explanation (including a Map card example), before the table of contents.
- **Clearer about the data source:** the EnBW API is only the source. Every station on EnBW's charging-station
  map is supported, whatever the operator; a new section explains this, that live status depends on the
  operator and that address search is Dutch.
- **API key steps:** step-by-step instructions for finding the key in the browser's developer tools.
- **Troubleshooting and FAQ:** entries for *Unknown* statuses, missing markers, "Is the API free to use?",
  "Does a free charge point stay free?" and "Where does my data go?".
- **Disclaimer on the use of the EnBW data**, in both languages: unofficial and unaffiliated, no public
  terms or licence found for the API, personal and non-commercial use only, the key and the way you use it
  are your responsibility, EnBW can change or block the API at any time, keep the load low.

### Upgrading
Update via HACS and restart Home Assistant. Settings and entities stay; a new diagnostic *Operator* sensor
appears per station.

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
