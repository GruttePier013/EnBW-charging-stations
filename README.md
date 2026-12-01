<p align="center">
  <img src="assets/logo.png" alt="EnBW charging stations" width="260">
</p>

<h1 align="center">EnBW charging stations for Home Assistant</h1>

<p align="center">
  See <b>which EnBW charge points are free right now</b>, right in Home Assistant.<br>
  Find stations on a map, add them as devices, and let them refresh automatically when you get close.
</p>

<p align="center">
  <a href="https://github.com/GruttePier013/EnBW-charging-stations/releases"><img src="https://img.shields.io/github/v/release/GruttePier013/EnBW-charging-stations" alt="Release"></a>
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS Custom"></a>
  <a href="https://github.com/GruttePier013/EnBW-charging-stations/actions/workflows/validate.yaml"><img src="https://github.com/GruttePier013/EnBW-charging-stations/actions/workflows/validate.yaml/badge.svg" alt="Validate"></a>
  <a href="https://github.com/GruttePier013/EnBW-charging-stations/actions/workflows/test.yml"><img src="https://github.com/GruttePier013/EnBW-charging-stations/actions/workflows/test.yml/badge.svg" alt="Test"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2026.2%2B-blue.svg" alt="Home Assistant 2026.2+">
  <img src="https://img.shields.io/badge/IoT%20class-cloud%20polling-orange.svg" alt="Cloud polling">
  <a href="https://analytics.home-assistant.io/custom_integrations.json"><img src="https://img.shields.io/badge/dynamic/json?url=https://analytics.home-assistant.io/custom_integrations.json&query=$.enbw_charging_stations.total&label=Usage&suffix=%20installs&cacheSeconds=15600" alt="Installs"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/GruttePier013/EnBW-charging-stations" alt="MIT"></a>
</p>

<p align="center">
  🇳🇱 <a href="docs/HANDLEIDING.md"><b>Nederlandstalige handleiding</b></a> ·
  📋 <a href="CHANGELOG.md">Changelog</a>
</p>

---

## Contents

- [Why this integration](#why-this-integration)
- [Features](#features)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Step 1: Install](#step-1-install)
- [Step 2: API key and defaults](#step-2-api-key-and-defaults)
- [Step 3: Add stations](#step-3-add-stations)
- [Stations on the map](#stations-on-the-map)
- [Entities](#entities)
- [Refreshing near the station](#refreshing-near-the-station)
- [Companion app activity](#companion-app-activity)
- [Action and events](#action-and-events)
- [Error protection](#error-protection)
- [Repairs and diagnostics](#repairs-and-diagnostics)
- [Troubleshooting](#troubleshooting)
- [FAQ](#faq)
- [Development](#development)
- [Disclaimer](#disclaimer)
- [License](#license)

---

## Why this integration

You drive to a charging station and it's full. The EnBW app can tell you in advance, but you have to
open it and look. This integration puts the availability in Home Assistant, where you can:

- see free charge points on a dashboard or on the HA map;
- get a notification when a charge point becomes free;
- refresh automatically only **when someone is on the way or nearby**, so the API isn't polled for nothing.

## Features

- 🔌 **Free charge points per station**, plus status per charge point, power, connectors and opening hours.
- 🗺️ **Map markers** that show at a glance whether there is room (two ticks, one tick, red cross, question mark).
- 🔍 **Search on a map** by place or address (typos in street names are corrected), or add a station by its number.
- 📍 **Smart refreshing**: only while a tracked person is in the station's zone, optionally only while approaching, per visit with a time limit.
- 🚶 **Companion app aware**: walking, running and cycling don't count as "on the way".
- 🔔 **Event** when a manual refresh shows that a charge point became free, and when a person enters the zone.
- 🛡️ **Error protection**: back-off per station, a global pause on repeated errors or HTTP 429, spread-out API calls.
- 🩺 **Repairs and diagnostics**: paused stations and API issues show under *Repairs*; diagnostics include the raw API answer (key masked).
- 🌍 English and Dutch translations.
- ✅ Test suite (pytest) and ruff.

## How it works

```mermaid
flowchart LR
    P[Person / phone] -->|location, activity| Z{In zone of station?}
    Z -- no --> N[No refresh]
    Z -- "yes (new visit)" --> R[Refresh now, then every X min]
    R -->|stops after Y min| N
    B[Refresh button / action] --> API
    R --> API[(EnBW API)]
    S[Refresh schedule] --> API
    API --> E[Entities, map marker, events]
```

By default the refresh schedule is **Never**: the API is only called when you press *Refresh*, run
the action, a fixed schedule you choose runs, or a tracked person is in the zone of a station.

## Requirements

- Home Assistant **2026.2** or newer.
- An **EnBW API key** (see [step 2](#step-2-api-key-and-defaults)).
- For automatic refreshing: one or more **person** entities with a location (Companion app).

## Step 1: Install

### HACS (custom repository)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=GruttePier013&repository=EnBW-charging-stations&category=integration)

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/GruttePier013/EnBW-charging-stations`, category *Integration*.
2. Search for **EnBW Laadpalen** → *Download*.
3. Restart Home Assistant.
4. **Settings → Devices & services → Add integration → EnBW Laadpalen**.

### Manual

Download `enbw_charging_stations.zip` from the [latest release](https://github.com/GruttePier013/EnBW-charging-stations/releases/latest),
unpack it into `<config>/custom_components/enbw_charging_stations/` and restart Home Assistant.
Every release also has `enbw_charging_stations.zip.sha256`; check the download with
`sha256sum -c enbw_charging_stations.zip.sha256`.

The integration icon and logo show from Home Assistant 2026.3 (local brand images); on 2026.2 everything
else works.

## Step 2: API key and defaults

1. **API key** (once, shared by all stations). EnBW has no public sign-up. Use the key that the EnBW
   charging-station map sends from your browser (header `Ocp-Apim-Subscription-Key`). If the key is
   rejected later, Home Assistant asks you to re-authenticate.
2. **Defaults for new stations:** refresh schedule, zone radius, refresh in zone, and its interval and
   maximum duration. You can change them later under *Configure → Settings*.

## Step 3: Add stations

1. **Search on the map:** type a place or address and press Enter; the pin jumps there. Small typos
   in a street name are corrected automatically. Move the pin and set the search radius (50–5000 m).
   Or choose *Enter station number*.
2. **Pick results:** tick the stations you want. Each station becomes its own device. Every result
   shows two lines:
   ```
   Main street 1, Amsterdam
   2/10 available, ⚡17kW power, 📍1234567, 140m from home
   ```
   (free/total charge points, highest power, location code, distance from your home location)
3. **Per station:** a name, and optionally the **connector types** and **minimum power** that count.

Later you manage everything under **Configure**: add, edit or remove stations (also via *Delete
device*), choose tracked persons, defaults, error protection and the API key. In *Edit station* you
can **move the station's pin on the map**; *Restore EnBW position* resets it.

## Stations on the map

Each station gets a sensor named after its street and house number, with a state such as
`2/10 available`. It has `latitude` and `longitude`, and a marker that follows the availability:

| Marker | Meaning |
|:---:|---|
| <img src="custom_components/enbw_charging_stations/static/station_available_2.png" width="72" alt="Two ticks"> | 2 or more charge points free |
| <img src="custom_components/enbw_charging_stations/static/station_available.png" width="72" alt="One tick"> | 1 charge point free |
| <img src="custom_components/enbw_charging_stations/static/station_unavailable.png" width="72" alt="Red cross"> | nothing free, or closed |
| <img src="custom_components/enbw_charging_stations/static/station_unknown.png" width="72" alt="Question mark"> | unknown, no data, or older than 1 day |

Turn the markers off under *Configure → Settings* to get the plain icon.

## Entities

Entity IDs start with `enbw_chargepoint_<station>_`, for example
`sensor.enbw_chargepoint_main_street_14_distance`. Names follow the Home Assistant language
(English or Dutch); IDs are always English.

### Per station

| Entity (ID suffix) | Content |
|---|---|
| **Station on map** (`location`) | street and house number, state `2/4 available`, map marker; attributes `open`, `opening_hours`, `next_opening`, `next_closing` |
| **Available charge points** (`points_available`) | number of free charge points (for automations and graphs) |
| **Availability (visual)** (`availability_visual`) | one icon per charge point, e.g. `🅿️/⛔`: 🅿️ free, ⛔ occupied or closed, ⚫ fault, unknown or stale |
| **Availability** (`availability`) | binary sensor: at least one charge point free |
| **Charge point 1 - 17kW**, … (`point_1`, …) | binary sensor per charge point: *Occupied*, *Free* or *Unknown* |
| **Charge point available** (`event`) | event entity, see [Action and events](#action-and-events) |
| **Persons nearby** (`person_nearby`), **Zone radius** (`zone_radius`) | who is in the zone, and how large the zone is |
| **Refresh** (`refresh`), **Refresh schedule** (`refresh_schedule`) | manual refresh, and a fixed schedule (default *Never*) |
| **Refresh in zone** (`zone_refresh`), **Refresh when approaching** (`zone_refresh_approach`), **Zone refresh interval** (`zone_refresh_interval`), **Stop zone refresh after** (`zone_refresh_stop`) | see [Refreshing near the station](#refreshing-near-the-station) |

### Global

| Entity | Content |
|---|---|
| **Refresh all stations** (`enbw_chargepoint_refresh_all`) | button that refreshes every station at once |

### Diagnostics (hidden under *Diagnostic* on the device)

| Entity | Content |
|---|---|
| Maximum power (`power_max`) | highest power of the station |
| Person distance (`person_distance`) | km; attributes `person`, `in_zone`, `approaching` |
| Connector types (`connector_types`) | *disabled by default* |
| Paused after errors (`error_paused`) | binary sensor |
| Consecutive errors (`error_count`) | *disabled by default* |
| Distance (`distance`) | metres from your home location, *disabled by default* |
| Location code (`id`), Fetched charge points (`points_fetched`), Data timestamp (`data_timestamp`) | |

### Refresh schedules

*Never* (default) · *Daily (06:00)* · *Hourly* · *Every 30 min (06–09)* · *Every 30 min (16–19)* ·
*Every 15 min* · *Every 5 min* · *Every 5 min (06–09 and 16–19)*

## Refreshing near the station

Refreshing works per **visit**, so the API is not called for nothing:

1. **Away:** nothing is refreshed.
2. **Arrival in the zone:** one refresh, then every X minutes (*On entry (once)*, 2, 5, 10 or 15 min; default 5).
3. **Only when approaching** (default on): only refresh when someone came at least 25 m closer.
4. **Stop after** 10, 30, 60, 120 min or *Unlimited* (default 30 min), even if you are still there.
5. **A new visit** only starts after the zone was empty for the *cooldown* (default 15 min).
   Several persons share one visit.

*Refresh in zone* is the master switch: off means no refreshing by presence.

## Companion app activity

If a tracked person's phone has the Companion app's *Detected activity* sensor enabled, it is used automatically:

- **Walking** (`walking`), **running** (`running`) and **cycling** (`on_bicycle`) don't count for the zone.
  Everything else counts, including `still`: a car that just parked often reports `still`.
  Without the sensor (or when it is `unavailable`) the zone works on location only.
- When a person enters the zone, the event `enbw_charging_stations_person_in_zone` fires with
  `station_id`, `station_name`, `person`, `entity_id`, `activity` and `distance_m`.

## Action and events

**Action** `enbw_charging_stations.refresh` refreshes immediately: without a target (`data: {}`)
all stations; with a target (devices, entities or area, selectable in the UI) only those.

**Event** `enbw_charging_stations_charge_point_available` fires when a **manual refresh** (button or
action) shows that a charge point became free (it was occupied, unknown or out of service).
*Free to free* and automatic refreshes don't fire it. Data: `station_id`, `station_name`,
`charge_point`, `number`, `evse`, `power_kw`, `connectors`, `available`, `total`, `persons`.

```yaml
triggers:
  - trigger: event
    event_type: enbw_charging_stations_charge_point_available
actions:
  - action: notify.mobile_app_phone
    data:
      message: "{{ trigger.event.data.charge_point }} is free at {{ trigger.event.data.station_name }}"
```

## Error protection

- **Per station:** after an error the integration waits longer each time (up to 15 min). After X errors
  in a row (default 5) the station is paused, with a notice under *Repairs*.
  A paused station is retried automatically every 60 minutes and resumes on success.
- **Whole API:** after X errors in a row (default 10), or X failed calls among the last 2·X, all automatic
  calls pause temporarily, with a longer pause each time it happens again.
- **Rate limit (HTTP 429):** no calls at all, also not manual ones, until EnBW's `Retry-After` has passed
  (seconds or a date; 5 minutes when missing, at most 30 minutes).
- **Spreading:** every API call, automatic or manual, waits until at least N seconds (default 3 s) have
  passed since the previous one. *Refresh all* and a refresh after a restart form a queue, not a burst.
- **One call per station:** when a schedule, a zone entry and the button ask for the same station at the
  same moment, they share one call.
- The *Refresh* button and the `enbw_charging_stations.refresh` action bypass a station's pause and
  back-off, and the API pause after errors (to check whether it works again), and resume on success. They
  do not bypass the spreading or an EnBW rate limit.

Everything is adjustable under *Configure → Settings*.

## Repairs and diagnostics

| Repair | When |
|---|---|
| **Station paused** | a station hit the error limit |
| **API paused** | too many errors in a row or in a short time |
| **EnBW rate limit** | EnBW answered HTTP 429; all calls wait |

**Stale data:** if the last successful update is older than 1 day (for example with schedule *Never*),
*Availability (visual)* shows ⚫ and the map marker becomes a grey question mark.

**Diagnostics:** *Devices & services → EnBW Laadpalen → ⋮ → Download diagnostics* contains the
configuration, API health, the zone/visit state and the raw EnBW answer per station. Because diagnostics
are often attached to public issues, the API key, the selected persons and all coordinates are masked,
and persons in the zone are shown as `person_1`, `person_2`, …

Debug logging:

```yaml
logger:
  logs:
    custom_components.enbw_charging_stations: debug
```

## Troubleshooting

| Symptom | Check |
|---|---|
| "Invalid API key" / re-authentication | Get the current key from the EnBW map in your browser (`Ocp-Apim-Subscription-Key`). |
| Nothing refreshes | The schedule is *Never* by default. Is *Refresh in zone* on, is a person selected under *Configure*, and does the person have a location? |
| Refreshes stop while still at the station | *Stop zone refresh after* is reached (default 30 min). Choose a longer time or *Unlimited*. |
| Status seems wrong | Download diagnostics and compare with the raw API answer. |
| Station paused | See *Repairs*. It is retried every hour; press *Refresh* to try now. |
| Refresh button does nothing | An EnBW rate limit may be active (see *Repairs*); it ends by itself. |

## FAQ

**Is this the official EnBW integration?**
No, see the [disclaimer](#disclaimer).

**Why is the default schedule "Never"?**
The API is undocumented. Calling it only when it matters (button, presence, your own automation) keeps the load low.

**How are unknown statuses counted?**
Statuses that indicate a defect (`OUT_OF_SERVICE`, `INOPERATIVE`, `FAULTED`, …) count as *out of
service*; `UNKNOWN` counts as unknown. A status the integration does not know at all counts as occupied
(never as free), is logged once as a warning and is listed under `unrecognized_statuses` in the
diagnostics. Please open an issue when you see one.

**Does it work outside the Netherlands?**
Any station on the EnBW map can be added. The address search uses the Dutch PDOK service, but
*Enter station number* works for any station.

## Development

```bash
pip install -r requirements_test.txt
ruff check . && ruff format --check .
pytest
```

GitHub Actions run on every push and pull request: HACS validation, hassfest, ruff and pytest (against the
newest Home Assistant and the minimum version from `hacs.json`).

**Making a release:** raise `version` in `custom_components/enbw_charging_stations/manifest.json`, rename
`## Unreleased` in `CHANGELOG.md` to that version (`## 1.0.1`, for example), push, then run
*Actions → Make release → Run workflow*. The workflow tags `v<version>`, uses the changelog section as the
release text and attaches `enbw_charging_stations.zip` (installed by HACS) and its `.sha256` checksum.
A release published by hand in the GitHub web interface gets both files from *Release assets*; run that
workflow by hand to add them to an older release (tag `v1.0.0`, for example).

Repository layout:

```
custom_components/enbw_charging_stations/   the integration
tests/                                      pytest suite
.github/workflows/                          validation, tests and the release workflow
assets/                                     README logo
docs/HANDLEIDING.md                         Dutch guide
```

## Disclaimer

This is an unofficial, community-made integration. It is not affiliated with, endorsed by or supported
by EnBW. *EnBW* and its logo belong to their owners. The integration uses an undocumented API that
can change or disappear, and comes without any warranty.

## License

**MIT** (see [LICENSE](LICENSE)).
