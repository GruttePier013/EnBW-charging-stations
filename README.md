<p align="center">
  <img src="assets/logo.png" alt="EnBW charging stations" width="260">
</p>

<h1 align="center">EnBW charging stations for Home Assistant</h1>

<h3 align="center">🇳🇱 Free or occupied? Put the charge points you use on your HA map, and check them when you are about to arrive.</h3>

<p align="center">
  See <b>which charge points are free right now</b>, right in Home Assistant: at EnBW's own stations
  and at every other network on EnBW's charging-station map.<br>
  Find stations on a map, add them as devices, see them as markers on the HA map, and let them refresh
  only when you get close.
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
  <a href="#step-1-install"><b>Install</b></a> ·
  <a href="#map-markers-see-at-a-glance-where-there-is-room"><b>Map markers</b></a> ·
  <a href="#disclaimer-and-use-of-the-enbw-data"><b>Disclaimer</b></a> ·
  🇳🇱 <a href="docs/HANDLEIDING.md"><b>Nederlandstalige handleiding</b></a> ·
  📋 <a href="CHANGELOG.md">Changelog</a>
</p>

> [!IMPORTANT]
> **Unofficial integration.** It reads the same API as EnBW's public station finder, with the key your own
> browser receives from that page. EnBW publishes no developer terms or licence for that API. Use it for
> personal, non-commercial purposes and at your own risk. Read the
> [disclaimer](#disclaimer-and-use-of-the-enbw-data) before you install.

> [!TIP]
> **Fresh data when you are about to need it, not a poll every minute, day and night.** This integration
> does not poll by default (*Never*). It asks EnBW only when the answer is going to be used:
>
> - 📍 **When you come near a station:** a person enters the station's zone (one refresh on entry, then at
>   the interval you choose while someone is there, stopping after the time you set), optionally **only
>   while someone is getting closer**.
> - 🗓️ **On a schedule you pick per station**, for example every 30 minutes between 06:00 and 09:00.
> - 👆 **On demand:** the *Refresh* button, or the `refresh` action from your own automation.
>
> It also shows **since when** a charge point has its status (EnBW's own time) and who **operates** the
> station, and puts a notice under *Repairs* when EnBW drops a station or moves its API. Who is where stays in your Home Assistant: persons are opt-in and never sent to EnBW (see
> [Privacy and security](#privacy-and-security)). See [Refreshing near the station](#refreshing-near-the-station).

---

## Features

- 🔌 **Free charge points per station**, plus the status of every charge point, its power, connectors and
  the opening hours.
- 🌍 **Any station on EnBW's map, whatever the operator.** Not only EnBW-branded stations: the map also shows
  the stations of many other networks (see [Which stations are supported?](#which-stations-are-supported)).
- 🗺️ **Availability markers on the Home Assistant map:** two ticks, one tick, red cross or question mark,
  so you see at a glance where there is room (see [Map markers](#map-markers-see-at-a-glance-where-there-is-room)).
- 🔍 **Search on a map** by place or address (typos in street names are corrected), or add a station by its number.
- 📍 **Smart refreshing:** only while a tracked person is in the station's zone, optionally only while
  approaching, per visit with a time limit. The default schedule is *Never*.
- 🚶 **Companion app aware:** walking, running and cycling don't count as "on the way".
- 🔔 **Events** when a refresh shows that a charge point became free or occupied (with EnBW's time of the change), and when a person enters a zone.
- 🏢 **Who runs it:** the operator of every station, as a diagnostic sensor and on the map marker.
- 🕒 **Since when:** every charge point shows since when it has its current status (`status_changed_at`, taken from the time EnBW reports).
- 🛡️ **Gentle on the API:** every call is spaced out, with back-off per station, a global pause on repeated
  errors, and full respect for HTTP 429 rate limits.
- 🩺 **Repairs, log and diagnostics:** a station that EnBW no longer knows, a moved or changed EnBW API,
  paused stations and rate limits show under *Repairs* and in the log; diagnostics include the raw API
  answer, with the key masked.
- 🌐 English and Dutch translations.

## Map markers: see at a glance where there is room

Every station gets a map sensor with `latitude` and `longitude`, and a picture that follows the
availability. Put the sensors on a **Map card** and you see before you leave which stations have room:

| <img src="custom_components/enbw_charging_stations/static/station_available_2.png" width="96" alt="Two ticks"> | <img src="custom_components/enbw_charging_stations/static/station_available.png" width="96" alt="One tick"> | <img src="custom_components/enbw_charging_stations/static/station_unavailable.png" width="96" alt="Red cross"> | <img src="custom_components/enbw_charging_stations/static/station_unknown.png" width="96" alt="Question mark"> |
|:---:|:---:|:---:|:---:|
| **2 or more** charge points free | **1** charge point free | **Full** (nothing free) or closed | **Unknown:** no data, or older than 1 day |

- The marker changes with every refresh. When the data is older than 1 day it turns into the grey question
  mark, so an old "free" never fools you.
- The pictures are small files that come with the integration and are served by your own Home Assistant:
  nothing is loaded from the internet.
- The state of the same sensor is readable text such as `2/10 available`, with attributes (`open`,
  `opening_hours`, `next_opening`, `next_closing`, …) that you can use in cards and templates.
- Don't want the pictures? Turn off *Use the availability picture on the HA map* under
  *Configure → Settings* to get the plain icon.

A Map card with two stations and a person (the entity IDs start with the station name you chose):

```yaml
type: map
entities:
  - entity: sensor.enbw_chargepoint_main_street_14_location
  - entity: sensor.enbw_chargepoint_station_square_3_location
  - entity: person.alice
```

---

## Contents

- [Which stations are supported?](#which-stations-are-supported)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Step 1: Install](#step-1-install)
- [Step 2: API key and defaults](#step-2-api-key-and-defaults)
- [Step 3: Add stations](#step-3-add-stations)
- [Entities](#entities)
- [Refreshing near the station](#refreshing-near-the-station)
- [Companion app activity](#companion-app-activity)
- [Action and events](#action-and-events)
- [Error protection](#error-protection)
- [Repairs and diagnostics](#repairs-and-diagnostics)
- [Troubleshooting](#troubleshooting)
- [FAQ](#faq)
- [Development](#development)
- [Privacy and security](#privacy-and-security)
- [Disclaimer and use of the EnBW data](#disclaimer-and-use-of-the-enbw-data)
- [License](#license)

---

## Which stations are supported?

**Every station that EnBW's charging-station map shows, whatever the operator.** Besides its own stations,
EnBW's map includes those of its roaming partners (according to EnBW hundreds of other operators in 17
European countries). You can add any of them: search by place or address, or enter the station number.

- **Live status depends on the operator.** The integration shows what EnBW receives from the operator. A
  station or charge point without a live status shows as *Unknown*.
- **See who runs a station.** The *Operator* sensor shows the operator's name when EnBW sends one, otherwise
  the operator code from the charge points' EVSE ids (for example `DE*ENB`).
- **Busy areas.** If EnBW answers a search with grouped entries instead of stations, they are split by
  searching smaller parts of the area (a limited number of extra requests), so no station goes missing.
- **Address search is Dutch.** It uses the Dutch PDOK service. For stations elsewhere, use *Enter station
  number* (the location code).
- **Terms used:** a *station* is a location (one device in Home Assistant); a *charge point* is a single
  plug-in point at that station.

## How it works

You drive to a charging station and it's full. EnBW's app can tell you in advance, but you have to open it
and look. This integration puts the availability in Home Assistant, where you can show it on a dashboard or
map, get a notification when a charge point becomes free, and refresh automatically only **when someone is
on the way or nearby**, so the API isn't polled for nothing.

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
2. Search for **EnBW Laadpalen** (the name of the integration in Home Assistant) → *Download*.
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

1. **API key** (once, shared by all stations). EnBW has no public sign-up, so you use the key that its own
   station finder sends from your browser:
   1. Open the [EnBW station finder](https://www.enbw.com/elektromobilitaet/unterwegs-laden#ladestations-finder)
      and open your browser's developer tools (F12) on the *Network* tab.
   2. Click a station on the map and find the request to `/emobility-public-api/api/v1/chargestations`.
   3. Copy the value of the request header `Ocp-Apim-Subscription-Key` into Home Assistant.

   Keep the key to yourself and don't post it in issues (diagnostics mask it). If EnBW rejects the key
   later, Home Assistant asks you to re-authenticate. Please read the
   [disclaimer](#disclaimer-and-use-of-the-enbw-data) first.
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

## Entities

Entity IDs start with `enbw_chargepoint_<station>_`, for example
`sensor.enbw_chargepoint_main_street_14_location`. New stations are named without postcode and country
("Main Street 14, Exampletown"); stations added earlier keep their name and IDs. Names follow the Home Assistant language
(English or Dutch); IDs are always English.

### Per station

| Entity (ID suffix) | Content |
|---|---|
| **Station on map** (`location`) | street and house number, state `2/4 available`, the [map marker](#map-markers-see-at-a-glance-where-there-is-room); attributes `open`, `opening_hours`, `next_opening`, `next_closing`, `operator`, `operator_id` |
| **Charge point 1 - 17kW**, … (`point_1`, …) | binary sensor per charge point: *Occupied*, *Free* or *Unknown*; attribute `status_changed_at` is the time EnBW reports for the current status (if EnBW sends none, the moment a refresh first saw it change; empty until then) |
| **Charge point changed** (`event`) | event entity (types *available* and *occupied*), see [Action and events](#action-and-events); unavailable while nobody is in the zone, unless a refresh schedule is set |
| **Last status change** (`last_status_change`) | timestamp of the newest status change of any charge point at the station (EnBW's time) |
| **Zone activity** (`zone`), **Zone radius** (`zone_radius`) | event entity (only with tracked persons selected): someone enters or leaves the zone, a refresh visit starts or ends (see [Zone events](#zone-events)); and how large the zone is |
| **Refresh** (`refresh`), **Refresh schedule** (`refresh_schedule`) | manual refresh, and a fixed schedule (default *Never*) |
| **Refresh in zone** (`zone_refresh`), **Refresh when approaching** (`zone_refresh_approach`), **Zone refresh interval** (`zone_refresh_interval`), **Stop zone refresh after** (`zone_refresh_stop`) | see [Refreshing near the station](#refreshing-near-the-station) |

### Disabled by default

These repeat what the map sensor and the charge points already say. Enable them under *Settings → Devices &
services → EnBW Laadpalen → Entities* if you want them (stations that were set up before keep what they had):

| Entity | Content |
|---|---|
| **Available charge points** (`points_available`) | number of free charge points (for graphs and automations); attributes `total`, `occupied` |
| **Availability (visual)** (`availability_visual`) | one icon per charge point, e.g. `🅿️/⛔`: 🅿️ free, ⛔ occupied or closed, ⚫ fault, unknown or stale |
| **Availability** (`availability`) | binary sensor: at least one charge point free |

The distance to the nearest person is not an entity any more; it is part of the diagnostics download.

### Global

| Entity | Content |
|---|---|
| **Refresh all stations** (`enbw_chargepoint_refresh_all`) | button that refreshes every station at once |

### Diagnostics (hidden under *Diagnostic* on the device)

| Entity | Content |
|---|---|
| Maximum power (`power_max`) | highest power of the station |
| Connector types (`connector_types`) | *disabled by default* |
| Paused after errors (`error_paused`) | binary sensor |
| Consecutive errors (`error_count`) | *disabled by default* |
| Distance (`distance`) | metres from your home location, *disabled by default* |
| Operator (`operator`) | operator name, or the operator code of the EVSE ids; attributes `operator_name`, `operator_id` |
| Data timestamp (`data_timestamp`) | |
| Location code (`id`), Fetched charge points (`points_fetched`) | *disabled by default* |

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

**Persons are opt-in.** Only the persons you select under *Configure → Settings* (*Tracked persons*) are
followed. With nobody selected there is no zone refreshing and no *Zone activity* entity.

## Companion app activity

If a tracked person's phone has the Companion app's *Detected activity* sensor enabled, it is used automatically:

- **Walking** (`walking`), **running** (`running`) and **cycling** (`on_bicycle`) don't count for the zone.
  Everything else counts, including `still`: a car that just parked often reports `still`.
  Without the sensor (or when it is `unavailable`) the zone works on location only.
- The activity at the moment someone enters the zone is in the `activity` attribute of the
  [zone event](#zone-events).

## Action and events

**Action** `enbw_charging_stations.refresh` refreshes immediately: without a target (`data: {}`)
all stations; with a target (devices, entities or area, selectable in the UI) only those.

**Events** `enbw_charging_stations_charge_point_available` and `enbw_charging_stations_charge_point_occupied`
fire at **every refresh** (automatic, zone, manual or action) that shows a charge point became free or
occupied since the previous one. The first refresh after loading never fires. A change is recognised by
the status, or by EnBW's own change time when the status looks the same (it changed and changed back
in between). Moves to or from *unknown* and *out of service* fire only *available*. Data: `station_id`,
`station_name`, `charge_point`, `number`, `evse`, `power_kw`, `connectors`, `available`, `total`,
`changed_at` (EnBW's time of the change, if sent), `previous_status`.

The event entity (*Charge point changed*) mirrors both events. It is **unavailable** while nobody is in
the zone, because data is then only fetched at a manual refresh; with a refresh schedule it stays
available. The bus events fire either way, so use them as trigger in automations.

```yaml
triggers:
  - trigger: event
    event_type: enbw_charging_stations_charge_point_available
actions:
  - action: notify.mobile_app_phone
    data:
      message: "{{ trigger.event.data.charge_point }} is free at {{ trigger.event.data.station_name }}"
```

### Zone events

Who is near a station is not a sensor state (that would build a location history in the database), but
the event entity **Zone activity** (`event.enbw_chargepoint_<station>_zone`). Event types:

| Type | When |
|---|---|
| `person_entered` | a tracked person comes inside the radius (on foot or by bike doesn't count, see above) |
| `person_left` | a tracked person leaves the radius |
| `visit_started` | a refresh visit starts (only with *Refresh in zone* on) |
| `visit_ended` | the visit ends: the zone stayed empty for the cooldown, or *Refresh in zone* was turned off |

Attributes: `person` (name), `entity_id`, `distance_m` (rounded), `activity` and `in_zone` (how many
persons are in the zone now). The recorder only keeps the time and the type; the attributes are never
stored, so use them from the trigger:

```yaml
triggers:
  - trigger: state
    entity_id: event.enbw_chargepoint_main_street_14_zone
    not_from: unavailable
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type == 'person_entered' }}"
actions:
  - action: notify.mobile_app_phone
    data:
      message: >
        {{ trigger.to_state.attributes.person }} is near the charging station
        ({{ trigger.to_state.attributes.distance_m }} m)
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

Everything is adjustable under *Configure → Settings*. Please keep the spreading and the schedule modest:
the API belongs to EnBW (see the [disclaimer](#disclaimer-and-use-of-the-enbw-data)).

## Repairs and diagnostics

| Repair | When |
|---|---|
| **Station no longer known to EnBW** | EnBW answers *not found* for one station while the rest of the API works; the station was probably re-registered under a new number. Remove it and add it again through the search |
| **EnBW API changed or moved** | EnBW answers *not found* for the stations and for the area search, so the API itself has probably moved. Check HACS for an update or open an issue |
| **Station paused** | a station hit the error limit |
| **API paused** | too many errors in a row or in a short time |
| **EnBW rate limit** | EnBW answered HTTP 429; all calls wait |

Both *not found* cases are also written to the log as a warning, once. Which of the two it is, is decided
by one extra area search around the station, shared by all stations for a few minutes. If that check
itself fails, the problem is treated as an ordinary error (*Station paused* after the error limit).

**Stale data:** if the last successful update is older than 1 day (for example with schedule *Never*),
the map marker becomes a grey question mark (and *Availability (visual)*, if you enabled it, shows ⚫).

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
| "Invalid API key" / re-authentication | Get the current key from the EnBW station finder in your browser (`Ocp-Apim-Subscription-Key`), see [step 2](#step-2-api-key-and-defaults). |
| Nothing refreshes | The schedule is *Never* by default. Is *Refresh in zone* on, is a person selected under *Configure*, and does the person have a location? |
| Refreshes stop while still at the station | *Stop zone refresh after* is reached (default 30 min). Choose a longer time or *Unlimited*. |
| A station or charge point is *Unknown* | EnBW has no live status for it (the operator may not share one), or the data is older than 1 day. Press *Refresh*. |
| Status seems wrong | Download diagnostics and compare with the raw API answer. |
| *Station no longer known to EnBW* | EnBW gave the station a new number or removed it. Remove the station under *Configure* and add it again through the search (entity IDs follow the name you give it). |
| *EnBW API changed or moved* | Update the integration in HACS. If there is no update yet, open an issue and include the diagnostics. |
| Station paused | See *Repairs*. It is retried every hour; press *Refresh* to try now. |
| Refresh button does nothing | An EnBW rate limit may be active (see *Repairs*); it ends by itself. |
| No markers on the map | Add the station's `…_location` sensor to a **Map card**, and check that *Use the availability picture on the HA map* is on. |

## FAQ

**Is this the official EnBW integration?**
No, see the [disclaimer](#disclaimer-and-use-of-the-enbw-data).

**Does it only show EnBW-branded stations?**
No. It shows every station on EnBW's map, including those of other operators. See
[Which stations are supported?](#which-stations-are-supported).

**Is the EnBW API free to use?**
You don't pay for it, but there is no public sign-up, documentation or licence, so nothing says you may
use it. Treat it as a favour that EnBW can withdraw, use it only for yourself and keep the load low. Details
in the [disclaimer](#disclaimer-and-use-of-the-enbw-data).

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

**Where does my data go?**
Only to EnBW (station status, with your key) and, when you search by address, to the Dutch PDOK service.
No telemetry. See [Privacy and security](#privacy-and-security).

**Does a free charge point stay free?**
No. The status is a snapshot and nothing is reserved. Don't rely on it for anything time-critical.

## Development

```bash
pip install -r requirements_test.txt
ruff check . && ruff format --check .
pytest
```

The tests (pytest) and the linter (ruff) run in GitHub Actions on every push and pull request, together
with HACS validation and hassfest, against the newest Home Assistant and the minimum version from `hacs.json`.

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
SECURITY.md                                 how to report a security problem
```

## Privacy and security

- **No telemetry.** The integration contacts only two services: EnBW (`api.emp.emob-enbw.com`) for station
  data, and the Dutch PDOK Locatieserver (`api.pdok.nl`) to turn a place name or address into coordinates.
- **What EnBW receives:** the station numbers you added and, while you search, the area around the pin on
  the search map (by default your Home Assistant home location, unless you move it), together with your API
  key. The positions of your tracked persons are never sent; zones and distances are calculated inside
  Home Assistant.
- **What PDOK receives:** the text you type in the address search, only while you search.
- **The API key** is stored in the integration's configuration (so it can be in Home Assistant backups) and
  is sent to EnBW only. The integration does not write it to the log, and the diagnostics mask it.
- **Persons are opt-in:** only the persons you select are followed; nobody selected = nobody followed.
- **Persons and coordinates** stay inside Home Assistant. The diagnostics mask all coordinates, show
  persons as `person_1`, `person_2`, … and stations as `station_1`, `station_2`, …, and hide what pins down
  a station: name, address, station and EVSE ids, and the distance from home. The debug log names no persons.
- **No location history in the database.** Who is near a station is only in the attributes of the
  [zone event](#zone-events), which the recorder doesn't store, and in no bus event.
- **Sharing logs or diagnostics?** Check them first, and never post your key.
- **Security problems:** please report them privately, see [SECURITY.md](SECURITY.md).

## Disclaimer and use of the EnBW data

**Not affiliated.** This is an unofficial, community-made integration. It is not affiliated with, endorsed
by or supported by EnBW or by any operator whose stations it shows. *EnBW* and its logo belong to their
owners; they are used here only to say where the data comes from.

**Where the data comes from.** The integration calls the API behind EnBW's public charging-station map
(`api.emp.emob-enbw.com`). The author does not provide or distribute an API key: you use the key that the
map sends to your own browser.

**No permission found.** When this was checked (December 2026), EnBW offered no public developer portal,
documentation, sign-up, terms of use or open licence for this API. What EnBW does publish points the other
way:

- the terms of use of EnBW's website give no guarantee for the correctness, completeness or timeliness of
  the information, and EnBW may change it without notice;
- the terms of use of the EnBW mobility+ app say, as far as they could be found, that the station-location
  data shown there belongs to EnBW and may not be used for commercial purposes.

So the data is technically reachable without payment, but that is not a licence. If you want data with a
clear licence, look at official open-data sources instead; this integration cannot offer that.

**What that means for you**

- Use it for **personal, non-commercial purposes** only. Don't resell, publish or redistribute the data
  (for example on a public display or in a product).
- You are responsible for the way you use it and for the key you use. Whether EnBW allows it is between you
  and EnBW. Don't share your key, and don't post it in issues.
- EnBW can change, block or withdraw the API or the key at any moment, without notice. The integration can
  then stop working, and may have to be changed or removed.
- Keep the load low. The defaults (schedule *Never*, spreading, back-off, respect for HTTP 429) are there
  for that reason; please don't turn them down to poll aggressively.
- The data can be wrong, late or missing, and a free charge point is not reserved for you. Don't rely on it
  for anything time-critical.
- This is not legal advice.

The integration comes **without any warranty** and the author accepts no liability for its use.

## License

**MIT** (see [LICENSE](LICENSE)). The licence covers the code of this integration only, not the EnBW data,
name or logo.
