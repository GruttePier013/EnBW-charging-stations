"""Integration tests: setup, entities, flows, error protection, events (EnBW mocked)."""

import re
from contextlib import ExitStack
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.enbw_charging_stations import binary_sensor as binary_sensor_platform
from custom_components.enbw_charging_stations import sensor as sensor_platform
from custom_components.enbw_charging_stations.api import AddressNotFound
from custom_components.enbw_charging_stations.const import API_BASE, DOMAIN, PDOK_SUGGEST_URL, PDOK_URL
from custom_components.enbw_charging_stations.diagnostics import async_get_config_entry_diagnostics

from .test_parser import DETAIL

DEFAULTS = {
    "default_schedule": "never",
    "default_radius": 1000,
    "default_refresh_on_approach": True,
    "default_approach_only": True,
    "default_zone_interval": "every_5_min",
    "default_zone_stop_after": "30_min",
}
DETAIL_URL = f"{API_BASE}/chargestations/123"
LIST_RE = re.compile(rf"^{re.escape(API_BASE)}/chargestations\?")
STATION = {"id": "123", "name": "Proefstraat", "lat": 52.37, "lon": 4.90, "distance_m": 120}


TEST_PERSONS = ["person.alice", "person.bob"]


def entry(**options):
    options.setdefault("persons", TEST_PERSONS)  # persons are opt-in
    return MockConfigEntry(
        domain=DOMAIN, data={"api_key": "k", "stations": [STATION]}, options=options, unique_id=DOMAIN
    )


# Entities that are disabled by default for new installations; most tests read their states.
DISABLED_BY_DEFAULT = (
    (sensor_platform.FreePoints, "points_available"),
    (sensor_platform.AvailabilityVisual, "availability_visual"),
    (sensor_platform.FetchedCount, "points_fetched"),
    (sensor_platform.StationId, "id"),
    (binary_sensor_platform.Available, "availability"),
)


async def setup(hass, e, *, real_defaults=False):
    e.add_to_hass(hass)
    with ExitStack() as stack:
        if not real_defaults:
            for cls, _key in DISABLED_BY_DEFAULT:
                stack.enter_context(patch.object(cls, "_attr_entity_registry_enabled_default", True))
        assert await hass.config_entries.async_setup(e.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)


def eid(hass, platform, key):
    return er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"123_{key}")


def station_device(hass, e, key="123"):
    """The station's device (works on old and new HA; ``async_get_device`` is deprecated since 2026.x)."""
    from homeassistant.helpers import device_registry as dr

    devices = dr.async_entries_for_config_entry(dr.async_get(hass), e.entry_id)
    return next((d for d in devices if (DOMAIN, key) in d.identifiers), None)


async def test_entities(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(hass, entry())
    st = hass.states.get(eid(hass, "sensor", "location"))
    assert st.state == "2/4 available" and len(st.attributes["charge_points"]) == 4
    assert hass.states.get(eid(hass, "sensor", "points_available")).state == "2"
    assert hass.states.get(eid(hass, "sensor", "connector_types")) is None  # disabled by default (diagnostic)
    assert hass.states.get(eid(hass, "binary_sensor", "availability")).state == "on"
    visual = hass.states.get(eid(hass, "sensor", "availability_visual"))
    assert visual.state == "🅿️/⛔/🅿️/⚫" and visual.attributes["per_charge_point"][1] == {
        "charge_point": "Charge point 2 - 150kW",
        "icon": "⛔",
    }
    assert hass.states.get(eid(hass, "sensor", "id")).state == "123"
    reg = er.async_get(hass)
    expected = {
        "A": ("off", "Charge point 1 - 150kW"),
        "B": ("on", "Charge point 2 - 150kW"),
        "C": ("off", "Charge point 3 - 22kW"),
        "D": ("unknown", "Charge point 4 - 22kW"),
    }
    for evse, (state, name) in expected.items():
        ent_id = reg.async_get_entity_id("binary_sensor", DOMAIN, f"123_point_{evse}")
        assert hass.states.get(ent_id).state == state
        assert hass.states.get(ent_id).attributes["friendly_name"].endswith(name)
    assert hass.states.get(eid(hass, "sensor", "location")).attributes["latitude"] == 52.37
    assert hass.states.get(eid(hass, "select", "refresh_schedule")).state == "never"
    assert aioclient_mock.call_count == 1  # only the first refresh


async def test_filter_and_refresh_button(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = MockConfigEntry(
        domain=DOMAIN, data={"api_key": "k", "stations": [{**STATION, "plugs": ["CCS"]}]}, unique_id=DOMAIN
    )
    await setup(hass, e)
    assert hass.states.get(eid(hass, "sensor", "location")).state == "1/2 available"
    await hass.services.async_call("button", "press", {"entity_id": eid(hass, "button", "refresh")}, blocking=True)
    assert aioclient_mock.call_count == 2


async def test_unavailable_when_api_fails_and_recovers(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, status=500)
    await setup(hass, entry())
    assert hass.states.get(eid(hass, "sensor", "location")).state == "Unknown"  # marker stays, grey question mark
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await hass.services.async_call("button", "press", {"entity_id": eid(hass, "button", "refresh")}, blocking=True)
    assert hass.states.get(eid(hass, "sensor", "location")).state == "2/4 available"


async def test_auth_failure_starts_reauth(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, status=401)
    e = entry()
    await setup(hass, e)
    assert any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())


def _coord(hass: HomeAssistant):
    """The coordinator of the (single) test station."""
    e = hass.config_entries.async_entries(DOMAIN)[0]
    return next(iter(e.runtime_data.coordinators.values()))


async def test_old_person_entities_removed(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    reg = er.async_get(hass)
    e = entry()
    e.add_to_hass(hass)
    # old 'Persoon nabij' binary_sensor and 'Persons nearby' sensor from earlier versions
    reg.async_get_or_create("binary_sensor", DOMAIN, "123_nearby", config_entry=e)
    reg.async_get_or_create("sensor", DOMAIN, "123_person_nearby", config_entry=e)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert reg.async_get_entity_id("binary_sensor", DOMAIN, "123_nearby") is None
    assert reg.async_get_entity_id("sensor", DOMAIN, "123_person_nearby") is None


async def test_zone_event_entity(hass: HomeAssistant, aioclient_mock):
    """Entering/leaving fires on the zone event entity; who and how far never reach the recorder or the bus."""
    from pytest_homeassistant_custom_component.common import async_capture_events

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(hass, entry())
    zone = eid(hass, "event", "zone")
    assert hass.states.get(zone).state == "unknown"  # available, nothing happened yet
    bus = async_capture_events(hass, "*")
    fired: list[dict] = []

    @callback
    def _record(event):
        new = event.data["new_state"]
        if event.data["entity_id"] == zone and new and new.attributes["event_type"].startswith("person_"):
            fired.append(dict(new.attributes))

    hass.bus.async_listen("state_changed", _record)

    alice = {"latitude": 52.3701, "longitude": 4.9001, "friendly_name": "Alice"}
    hass.states.async_set("person.alice", "home", alice)
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set("person.bob", "home", {**alice, "friendly_name": "Bob"})
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set("person.alice", "not_home", {**alice, "latitude": 53.0, "longitude": 6.0})
    await hass.async_block_till_done(wait_background_tasks=True)

    assert [(a["event_type"], a["person"], a["in_zone"]) for a in fired] == [
        ("person_entered", "Alice", 1),
        ("person_entered", "Bob", 2),
        ("person_left", "Alice", 1),
    ]
    assert fired[0]["entity_id"] == "person.alice" and fired[0]["distance_m"] % 10 == 0

    # no bus event of this integration carries a person
    assert not [e for e in bus if e.event_type.startswith(DOMAIN)]

    # the recorder keeps only the event type
    entity = hass.data["entity_components"]["event"].get_entity(zone)
    unrecorded = entity._Entity__combined_unrecorded_attributes
    assert {"person", "entity_id", "activity", "distance_m", "in_zone"} <= unrecorded
    assert "event_type" not in unrecorded


async def test_zone_visit_events(hass: HomeAssistant, aioclient_mock):
    """With refreshing in the zone on, a visit start and end show up on the zone event entity."""
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    zone = eid(hass, "event", "zone")
    coordinator = next(iter(e.runtime_data.coordinators.values()))
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": eid(hass, "switch", "zone_refresh")}, blocking=True
    )
    coordinator.zone_cooldown_min = 0
    seen: list[str] = []

    @callback
    def _record(event):
        if event.data["entity_id"] == zone and event.data["new_state"]:
            seen.append(event.data["new_state"].attributes.get("event_type"))

    hass.bus.async_listen("state_changed", _record)
    alice = {"latitude": 52.3701, "longitude": 4.9001, "friendly_name": "Alice"}
    hass.states.async_set("person.alice", "home", alice)
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set("person.alice", "not_home", {**alice, "latitude": 53.0, "longitude": 6.0})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert seen == ["person_entered", "visit_started", "person_left", "visit_ended"]


async def test_title_renamed(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = MockConfigEntry(
        domain=DOMAIN, title="EnBW-laadpalen", data={"api_key": "k", "stations": [STATION]}, unique_id=DOMAIN
    )
    await setup(hass, e)
    assert e.title == "EnBW Laadpalen"


async def test_manual_flow_creates_entry(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(LIST_RE, json=[])
    aioclient_mock.get(DETAIL_URL, json={**DETAIL, "shortAddress": "Voorbeeldstad, Proefstraat 1"})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert r["step_id"] == "user"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"api_key": "k"})
    assert r["step_id"] == "defaults"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], DEFAULTS)
    assert r["type"] is FlowResultType.MENU
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "manual"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"station_ids": "123"})
    assert r["step_id"] == "station_details"
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"name": "Mijn paal", "plug_types": ["CCS"], "min_power": 0}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["data"]["api_key"] == "k" and r["data"]["stations"][0]["id"] == "123"
    assert r["options"]["default_zone_interval"] == "every_5_min" and r["options"]["default_radius"] == 1000
    assert r["data"]["stations"][0]["plugs"] == ["CCS"]


async def test_invalid_key(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(LIST_RE, status=401)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"api_key": "bad"})
    assert r["errors"] == {"base": "invalid_auth"}


async def test_search_flow_and_options_remove(hass: HomeAssistant, aioclient_mock):
    listing = [
        {"stationId": 123, "lat": 52.3701, "lon": 4.9001, "shortAddress": "Voorbeeldstad, Proefstraat 1"},
        {"stationId": 999, "lat": 53.0, "lon": 6.0},
    ]
    aioclient_mock.get(LIST_RE, json=listing)
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = MockConfigEntry(domain=DOMAIN, data={"api_key": "k", "stations": []}, unique_id=DOMAIN)
    await setup(hass, e)
    r = await hass.config_entries.options.async_init(e.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "search"})
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"location": {"latitude": 52.37, "longitude": 4.90, "radius": 250}}
    )
    assert r["step_id"] == "select_station_single"
    ph = r["description_placeholders"]
    assert (ph["count"], ph["total"]) == ("1", "344")  # 4 laadpunten: 150+150+22+22 kW
    assert (ph["status_0"], ph["power_0"], ph["code_0"]) == ("2/4", "150kW", "123")
    assert ph["dist_0"].endswith("m") or ph["dist_0"].endswith("km")  # distance from home
    label = r["data_schema"].schema["station_0"].config["options"][0]["label"]
    assert (
        label == "Voorbeeldstad, Proefstraat 1"
    )  # no country code  # row 1 = address; status and details are the helper text below it
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"station_0": ["0"]})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"name": "Paal", "min_power": 0})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [s["id"] for s in e.options["stations"]] == ["123"]
    assert eid(hass, "sensor", "location") is not None

    r = await hass.config_entries.options.async_init(e.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "remove_stations"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"remove": ["123"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert e.options["stations"] == []


async def test_map_picture_follows_availability(hass: HomeAssistant, aioclient_mock):
    free_a, busy, free_c = DETAIL["chargePoints"][0], DETAIL["chargePoints"][1], DETAIL["chargePoints"][2]
    aioclient_mock.get(DETAIL_URL, json={**DETAIL, "chargePoints": [free_a, free_c]})
    await setup(hass, entry())
    ent = eid(hass, "sensor", "location")
    base = "/enbw_charging_stations/static/"
    assert hass.states.get(ent).attributes["entity_picture"] == base + "station_available_2.png"
    for points, expected in (([free_a, busy], "station_available.png"), ([busy], "station_unavailable.png")):
        aioclient_mock.clear_requests()
        aioclient_mock.get(DETAIL_URL, json={**DETAIL, "chargePoints": points})
        await hass.services.async_call("button", "press", {"entity_id": eid(hass, "button", "refresh")}, blocking=True)
        assert hass.states.get(ent).attributes["entity_picture"] == base + expected


def test_brand_and_static_files_exist():
    from pathlib import Path

    base = Path(__file__).parent.parent / "custom_components" / DOMAIN
    for f in (
        "brand/icon.png",
        "brand/icon@2x.png",
        "brand/logo.png",
        "static/station_available.png",
        "static/station_available_2.png",
        "static/station_unknown.png",
        "static/station_unavailable.png",
    ):
        assert (base / f).is_file(), f


async def _zone_setup(hass, aioclient_mock, monkeypatch, approach_only=False):
    from custom_components.enbw_charging_stations import coordinator as coord_mod

    monkeypatch.setattr(coord_mod, "MIN_APPROACH_REFRESH_GAP", 0)
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(hass, entry())
    if not approach_only:
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": eid(hass, "switch", "zone_refresh_approach")}, blocking=True
        )


def _person(hass, near: bool):
    pos = {"latitude": 52.3701, "longitude": 4.9001} if near else {"latitude": 53.0, "longitude": 6.0}
    hass.states.async_set("person.alice", "home" if near else "not_home", pos)


async def _advance(hass, freezer, minutes: float):
    from datetime import timedelta

    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_zone_defaults(hass: HomeAssistant, aioclient_mock, monkeypatch):
    await _zone_setup(hass, aioclient_mock, monkeypatch, approach_only=True)
    assert hass.states.get(eid(hass, "select", "zone_refresh_interval")).state == "every_5_min"
    assert hass.states.get(eid(hass, "select", "zone_refresh_stop")).state == "30_min"
    assert hass.states.get(eid(hass, "number", "zone_radius")).state == "1000"
    assert hass.states.get(eid(hass, "switch", "zone_refresh_approach")).state == "on"


async def test_zone_visit_window(hass: HomeAssistant, aioclient_mock, monkeypatch, freezer):
    await _zone_setup(hass, aioclient_mock, monkeypatch)
    await _advance(hass, freezer, 6)
    assert aioclient_mock.call_count == 1  # nobody in the zone: nothing
    _person(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.call_count == 2  # binnenkomst: 1x
    for expected in (3, 4):
        await _advance(hass, freezer, 5)
        assert aioclient_mock.call_count == expected  # every 5 min
    # refreshing stops after 30 min, even though the person stays in the zone
    for _ in range(5):
        await _advance(hass, freezer, 5)
    count = aioclient_mock.call_count
    await _advance(hass, freezer, 5)
    await _advance(hass, freezer, 20)
    assert aioclient_mock.call_count == count
    assert 5 <= count - 2 <= 6


async def test_zone_cooldown_prevents_new_visit(hass: HomeAssistant, aioclient_mock, monkeypatch, freezer):
    await _zone_setup(hass, aioclient_mock, monkeypatch)
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": eid(hass, "select", "zone_refresh_interval"), "option": "on_entry"},
        blocking=True,
    )
    _person(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.call_count == 2  # nieuw bezoek
    _person(hass, False)
    await _advance(hass, freezer, 5)
    _person(hass, True)  # back within the cooldown (15 min): same visit, no refresh
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.call_count == 2
    _person(hass, False)
    await _advance(hass, freezer, 20)  # longer than the cooldown: the visit is over
    _person(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.call_count == 3  # nieuw bezoek


async def test_zone_switch_off_stops_everything(hass: HomeAssistant, aioclient_mock, monkeypatch, freezer):
    await _zone_setup(hass, aioclient_mock, monkeypatch)
    switch_id = eid(hass, "switch", "zone_refresh")
    await hass.services.async_call("switch", "turn_off", {"entity_id": switch_id}, blocking=True)
    _person(hass, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    await _advance(hass, freezer, 6)
    assert aioclient_mock.call_count == 1  # hoofdschakelaar uit
    await hass.services.async_call("switch", "turn_on", {"entity_id": switch_id}, blocking=True)
    await _advance(hass, freezer, 6)
    assert aioclient_mock.call_count == 2  # switched on while someone is in the zone: a visit starts, the interval runs


def _settings_input(**over):
    defaults = {**DEFAULTS, "apply_existing": False, **over.pop("defaults", {})}
    protection = {"max_errors": 5, "api_max_errors": 10, "api_spacing": 3, **over.pop("protection", {})}
    return {
        "persons": [],
        "zone_cooldown": 15,
        "defaults": defaults,
        "protection": protection,
        "api": {"api_key": over.pop("api_key", "k")},
        **over,
    }


async def _open_settings(hass, e):
    r = await hass.config_entries.options.async_init(e.entry_id)
    return await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "settings"})


async def test_settings_zone_cooldown_saved(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    r = await _open_settings(hass, e)
    assert r["step_id"] == "settings"
    r = await hass.config_entries.options.async_configure(r["flow_id"], _settings_input(zone_cooldown=30))
    await hass.async_block_till_done()  # the update listener reloads the entry
    assert r["type"] is FlowResultType.CREATE_ENTRY and e.options["zone_cooldown"] == 30
    assert e.options["default_zone_stop_after"] == "30_min"
    assert (e.options["max_errors"], e.options["api_max_errors"], e.options["api_spacing"]) == (5, 10, 3)


async def test_options_menu_has_no_api_key_entry(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    r = await hass.config_entries.options.async_init(e.entry_id)
    assert "api_key" not in r["menu_options"] and "settings" in r["menu_options"]


async def test_new_entities_start_with_defaults(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(
        hass,
        entry(
            default_schedule="hourly",
            default_radius=500,
            default_refresh_on_approach=False,
            default_approach_only=False,
            default_zone_interval="every_10_min",
            default_zone_stop_after="60_min",
        ),
    )
    assert hass.states.get(eid(hass, "select", "refresh_schedule")).state == "hourly"
    assert hass.states.get(eid(hass, "number", "zone_radius")).state == "500"
    assert hass.states.get(eid(hass, "switch", "zone_refresh")).state == "off"
    assert hass.states.get(eid(hass, "switch", "zone_refresh_approach")).state == "off"
    assert hass.states.get(eid(hass, "select", "zone_refresh_interval")).state == "every_10_min"
    assert hass.states.get(eid(hass, "select", "zone_refresh_stop")).state == "60_min"


async def test_settings_apply_to_existing_only_when_ticked(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    sel = eid(hass, "select", "zone_refresh_interval")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": sel, "option": "every_15_min"}, blocking=True
    )
    new = {
        "default_zone_interval": "every_2_min",
        "default_radius": 2000,
        "default_refresh_on_approach": False,
        "default_approach_only": False,
    }
    # checkbox off: only the defaults are saved, existing stations keep their choice
    r = await _open_settings(hass, e)
    await hass.config_entries.options.async_configure(r["flow_id"], _settings_input(defaults=new))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert e.options["default_zone_interval"] == "every_2_min"
    assert hass.states.get(eid(hass, "select", "zone_refresh_interval")).state == "every_15_min"
    assert hass.states.get(eid(hass, "number", "zone_radius")).state != "2000"
    # checkbox on: existing stations get the defaults too
    r = await _open_settings(hass, e)
    await hass.config_entries.options.async_configure(
        r["flow_id"], _settings_input(defaults={**new, "apply_existing": True})
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(eid(hass, "select", "zone_refresh_interval")).state == "every_2_min"
    assert hass.states.get(eid(hass, "number", "zone_radius")).state == "2000"
    assert hass.states.get(eid(hass, "switch", "zone_refresh")).state == "off"
    assert hass.states.get(eid(hass, "switch", "zone_refresh_approach")).state == "off"


async def test_settings_api_key_change(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    aioclient_mock.get(LIST_RE, status=401)
    r = await _open_settings(hass, e)
    r = await hass.config_entries.options.async_configure(r["flow_id"], _settings_input(api_key="bad"))
    assert r["type"] is FlowResultType.FORM and r["errors"] == {"base": "invalid_auth"}
    aioclient_mock.clear_requests()
    aioclient_mock.get(LIST_RE, json=[])
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    r = await hass.config_entries.options.async_configure(r["flow_id"], _settings_input(api_key="nieuw"))
    await hass.async_block_till_done()  # the update listener reloads the entry
    assert r["type"] is FlowResultType.CREATE_ENTRY and e.data["api_key"] == "nieuw"


def test_translation_placeholders_match():
    import json
    import re
    from pathlib import Path

    base = Path(__file__).parent.parent / "custom_components" / DOMAIN / "translations"
    nl, en = (json.loads((base / f"{x}.json").read_text()) for x in ("nl", "en"))

    def walk(a, b, path=""):
        if isinstance(a, dict):
            assert set(a) == set(b), path
            for k in a:
                walk(a[k], b[k], f"{path}.{k}")
        elif isinstance(a, str):
            assert set(re.findall(r"\{(\w+)\}", a)) == set(re.findall(r"\{(\w+)\}", b)), path

    walk(nl, en)  # HA falls back to English when placeholders differ


async def test_select_plural_step_and_total_power(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(
        LIST_RE,
        json=[{"stationId": 123, "lat": 52.3701, "lon": 4.9001}, {"stationId": 124, "lat": 52.3702, "lon": 4.9002}],
    )
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    aioclient_mock.get(
        f"{API_BASE}/chargestations/124", json={**DETAIL, "stationId": 124, "chargePoints": DETAIL["chargePoints"][:1]}
    )
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"api_key": "k"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], DEFAULTS)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "search"})
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"location": {"latitude": 52.37, "longitude": 4.90, "radius": 250}}
    )
    assert r["step_id"] == "select_station"  # meervoud: '2 Laadpalen gevonden.'
    ph = r["description_placeholders"]
    assert (ph["count"], ph["total"]) == ("2", "494")  # 344 + 150 kW
    assert set(r["data_schema"].schema) == {"station_0", "station_1"} and "dist_1" in ph and "power_1" in ph


async def test_zone_place_name_moves_pin_then_search(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(
        PDOK_URL,
        json={
            "response": {
                "docs": [
                    {
                        "weergavenaam": "Voorbeeldstad, Voorbeeldprovincie",
                        "centroide_ll": "POINT(4.9000 52.3233)",
                        "type": "woonplaats",
                    }
                ]
            }
        },
    )
    aioclient_mock.get(LIST_RE, json=[{"stationId": 123, "lat": 52.3233, "lon": 4.9000}])
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"api_key": "k"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], DEFAULTS)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "search"})
    assert list(r["data_schema"].schema)[0] == "address"  # the place name field is above the map
    home = {"latitude": hass.config.latitude, "longitude": hass.config.longitude, "radius": 250}
    # new place name -> the form reopens with pin, fields and place name at that place
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"address": "Voorbeeldstad", "location": home})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "search"
    sug = {str(k): k.description["suggested_value"] for k in r["data_schema"].schema if k.description}
    assert sug["location"]["latitude"] == 52.3233 and sug["address"] == "Voorbeeldstad, Voorbeeldprovincie"
    assert set(r["data_schema"].schema) == {"address", "location"}  # one pair of GPS fields: the map selector's own
    # pin verfijnd/bevestigd, plaatsnaam ongewijzigd -> nu pas zoeken
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"],
        {
            "address": "Voorbeeldstad, Voorbeeldprovincie",
            "location": {"latitude": 52.3233, "longitude": 4.9000, "radius": 250},
        },
    )
    assert r["step_id"] == "select_station_single"


async def test_zone_unknown_place_shows_error(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(PDOK_URL, json={"response": {"docs": []}})
    aioclient_mock.get(PDOK_SUGGEST_URL, json={"response": {"docs": []}, "spellcheck": {"suggestions": []}})
    aioclient_mock.get(LIST_RE, json=[])
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"api_key": "k"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], DEFAULTS)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "search"})
    home = {"latitude": hass.config.latitude, "longitude": hass.config.longitude, "radius": 250}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"address": "Nergensdorp", "location": home})
    assert r["errors"] == {"base": "address_not_found"}


async def test_geocode_prefers_woonplaats_for_plain_place_names(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.enbw_charging_stations.api import EnbwApi

    docs = {
        "response": {
            "docs": [
                {
                    "weergavenaam": "Proefdorp, Voorbeeldprovincie",
                    "centroide_ll": "POINT(4.90 52.37)",
                    "type": "woonplaats",
                }
            ]
        }
    }
    aioclient_mock.get(PDOK_URL, json=docs)
    aioclient_mock.get(PDOK_SUGGEST_URL, json={"response": {"docs": []}, "spellcheck": {"suggestions": []}})
    api = EnbwApi(async_get_clientsession(hass), "k")
    assert await api.async_geocode("Proefdorp") == (52.37, 4.90, "Proefdorp, Voorbeeldprovincie")
    assert aioclient_mock.mock_calls[0][1].query["fq"] == "type:woonplaats"
    await api.async_geocode("Voorbeeldlaan 1, Voorbeeldstad")  # with house number/comma: all types
    assert "fq" not in aioclient_mock.mock_calls[1][1].query


async def test_geocode_falls_back_to_any_type(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.enbw_charging_stations.api import EnbwApi

    aioclient_mock.get(PDOK_URL, json={"response": {"docs": []}})
    aioclient_mock.get(PDOK_SUGGEST_URL, json={"response": {"docs": []}, "spellcheck": {"suggestions": []}})
    with pytest.raises(AddressNotFound):
        await EnbwApi(async_get_clientsession(hass), "k").async_geocode("Nergensdorp")
    free_calls = [c for c in aioclient_mock.mock_calls if str(c[1]).startswith(PDOK_URL)]
    assert len(free_calls) == 2  # first populated places, then all types


async def test_default_device_name_has_no_postcode(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(LIST_RE, json=[])
    aioclient_mock.get(DETAIL_URL, json={**DETAIL, "shortAddress": "Voorbeeldlaan 14, 1234AB Voorbeeldstad, NL"})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"api_key": "k"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], DEFAULTS)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"next_step_id": "manual"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"station_ids": "123"})
    name_key = next(k for k in r["data_schema"].schema if k == "name")
    assert name_key.default() == "Voorbeeldlaan 14, Voorbeeldstad"  # no postcode, no country


# ---------------------------------------------------------------- error protection and API behaviour
async def test_api_spaces_automatic_calls(hass: HomeAssistant, aioclient_mock):
    import asyncio
    import time

    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.enbw_charging_stations.api import EnbwApi

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    api = EnbwApi(async_get_clientsession(hass), "k", spacing=0.05)
    started = time.monotonic()
    await asyncio.gather(*(api.async_detail("123", auto=True) for _ in range(4)))
    assert time.monotonic() - started >= 0.14  # three gaps of 0.05 s, even though all started at once
    started = time.monotonic()
    await asyncio.gather(*(api.async_detail("123") for _ in range(4)))  # manual calls are paced too
    assert time.monotonic() - started >= 0.14
    unpaced = EnbwApi(async_get_clientsession(hass), "k")  # the config flow's client has no spacing
    started = time.monotonic()
    await asyncio.gather(*(unpaced.async_detail("123") for _ in range(4)))
    assert time.monotonic() - started < 0.1


async def test_api_circuit_breaker_and_manual_bypass(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.enbw_charging_stations.api import EnbwApi, EnbwApiError, EnbwBlocked

    aioclient_mock.get(DETAIL_URL, status=500)
    api = EnbwApi(async_get_clientsession(hass), "k", max_errors=3)
    changes: list[bool] = []
    api.on_outage_change = changes.append
    for _ in range(3):
        with pytest.raises(EnbwApiError):
            await api.async_detail("123", auto=True)
    assert api.outage and changes == [True]
    calls = aioclient_mock.call_count
    with pytest.raises(EnbwBlocked):
        await api.async_detail("123", auto=True)  # paused: no request is made
    assert aioclient_mock.call_count == calls
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await api.async_detail("123")  # manual call bypasses the pause; success resets the breaker
    assert not api.outage and changes == [True, False] and api.consecutive_errors == 0


async def test_api_rate_limit_uses_retry_after(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.enbw_charging_stations.api import EnbwApi, EnbwApiError

    aioclient_mock.get(DETAIL_URL, status=429, headers={"Retry-After": "120"})
    api = EnbwApi(async_get_clientsession(hass), "k", max_errors=10)
    with pytest.raises(EnbwApiError):
        await api.async_detail("123", auto=True)
    assert api.outage and 100 < api.blocked_for <= 120


async def test_api_outage_creates_and_clears_repair_issue(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers import issue_registry as ir

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    api = e.runtime_data.api
    for _ in range(api._max_errors):
        api._record_failure()
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "api_paused")
    assert issue is not None and issue.translation_key == "api_paused"
    api._record_success()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "api_paused") is None


async def test_rate_limit_has_its_own_repair_text(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers import issue_registry as ir

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    e.runtime_data.api._record_failure(retry_after=120)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "api_paused")
    assert issue is not None and issue.translation_key == "api_rate_limited"
    assert 100 < int(issue.translation_placeholders["seconds"]) <= 120


async def test_rate_limit_also_blocks_manual_calls_and_survives_success(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.enbw_charging_stations.api import EnbwApi, EnbwApiError, EnbwBlocked

    aioclient_mock.get(DETAIL_URL, status=429, headers={"Retry-After": "120"})
    api = EnbwApi(async_get_clientsession(hass), "k")
    with pytest.raises(EnbwApiError):
        await api.async_detail("123")
    assert api.rate_limited
    calls = aioclient_mock.call_count
    with pytest.raises(EnbwBlocked):
        await api.async_detail("123")  # manual: refused without a request
    with pytest.raises(EnbwBlocked):
        await api.async_detail("123", auto=True)
    assert aioclient_mock.call_count == calls
    api._record_success()  # e.g. a 404 elsewhere: the API is healthy, but the rate limit stays
    assert api.rate_limited and api.blocked_for > 100


async def test_button_during_rate_limit_explains_and_keeps_the_data(hass: HomeAssistant, aioclient_mock):
    from homeassistant.exceptions import HomeAssistantError

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    e.runtime_data.api._record_failure(retry_after=120)
    calls = aioclient_mock.call_count
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call("button", "press", {"entity_id": eid(hass, "button", "refresh")}, blocking=True)
    assert err.value.translation_key == "rate_limited"
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
    assert aioclient_mock.call_count == calls

    # a rate limit that starts while a refresh waits in the queue: the last data stays visible
    await coordinator.async_manual_refresh()
    assert coordinator.last_update_success
    assert hass.states.get(eid(hass, "sensor", "location")).state == "2/4 available"


async def test_retry_after_as_http_date(hass: HomeAssistant, aioclient_mock):
    from datetime import UTC, datetime, timedelta
    from email.utils import format_datetime

    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.enbw_charging_stations.api import EnbwApi, EnbwApiError, parse_retry_after

    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert parse_retry_after("90") == 90
    assert parse_retry_after(format_datetime(now + timedelta(minutes=2), usegmt=True), now) == 120
    assert parse_retry_after(format_datetime(now - timedelta(minutes=2), usegmt=True), now) == 0
    assert parse_retry_after("soon") is None and parse_retry_after(None) is None

    later = format_datetime(datetime.now(UTC) + timedelta(seconds=200), usegmt=True)
    aioclient_mock.get(DETAIL_URL, status=429, headers={"Retry-After": later})
    api = EnbwApi(async_get_clientsession(hass), "k")
    with pytest.raises(EnbwApiError):
        await api.async_detail("123")
    assert 150 < api.blocked_for <= 200  # not the 300 s default


async def test_flapping_api_opens_the_breaker(hass: HomeAssistant, aioclient_mock):
    """Every other request fails: never 'consecutive', but the sliding window still pauses the API."""
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.enbw_charging_stations.api import EnbwApi

    api = EnbwApi(async_get_clientsession(hass), "k", max_errors=3)
    for _ in range(2):
        api._record_failure()
        api._record_success()
        assert not api.outage
    api._record_failure()  # third failure within the last six requests
    assert api.outage and api.consecutive_errors == 1
    first = api.blocked_for
    api._record_success()  # a manual check succeeds: breaker closes ...
    assert not api.outage
    api._record_failure()  # ... but the window is still bad: the next pause is longer
    assert api.outage and api.blocked_for > first


async def test_refresh_all_is_queued_not_a_burst(hass: HomeAssistant, aioclient_mock):
    import time

    stamps: list[float] = []

    async def record(method, url, data):
        stamps.append(time.monotonic())
        return AiohttpClientMockResponse(method, url, json=DETAIL)

    from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

    for sid in range(1, 5):
        aioclient_mock.get(f"{API_BASE}/chargestations/{sid}", side_effect=record)
    stations = [{**STATION, "id": str(i), "name": f"Paal {i}"} for i in range(1, 5)]
    e = MockConfigEntry(
        domain=DOMAIN, data={"api_key": "k", "stations": stations}, options={"api_spacing": 0.05}, unique_id=DOMAIN
    )
    await setup(hass, e)
    stamps.clear()
    await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
    assert len(stamps) == 4
    gaps = [b - a for a, b in zip(stamps, stamps[1:], strict=False)]
    assert min(gaps) >= 0.045


def _slow_detail(payloads: list[dict], calls: list[int], status: int = 200):
    """aioclient_mock side effect: answers after a short delay with the next payload, counting the calls."""
    import asyncio

    from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

    async def answer(method, url, data):
        calls.append(1)
        await asyncio.sleep(0.02)
        payload = payloads[min(len(calls), len(payloads)) - 1]
        return AiohttpClientMockResponse(method, url, status=status, json=payload)

    return answer


async def test_concurrent_refreshes_of_one_station_share_one_call(hass: HomeAssistant, aioclient_mock):
    import asyncio

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    calls: list[int] = []
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, side_effect=_slow_detail([DETAIL], calls))
    await asyncio.gather(
        coordinator.async_auto_refresh(),  # schedule
        coordinator.async_auto_refresh(),  # zone entry at the same moment
        coordinator.async_manual_refresh(),  # button
    )
    assert len(calls) == 1
    await coordinator.async_manual_refresh()  # after it finished, a new request fetches again
    assert len(calls) == 2


async def test_manual_request_joining_an_automatic_fetch_still_fires_the_event(hass: HomeAssistant, aioclient_mock):
    import asyncio

    from pytest_homeassistant_custom_component.common import async_capture_events

    from custom_components.enbw_charging_stations.const import EVENT_CHARGE_POINT_AVAILABLE

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    events = async_capture_events(hass, EVENT_CHARGE_POINT_AVAILABLE)
    points = DETAIL["chargePoints"]
    freed = {**DETAIL, "chargePoints": [points[0], {**points[1], "status": "AVAILABLE"}, *points[2:]]}
    calls: list[int] = []
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, side_effect=_slow_detail([freed], calls))
    auto = hass.async_create_task(coordinator.async_auto_refresh())
    await asyncio.sleep(0)  # the automatic fetch is running
    await coordinator.async_manual_refresh()  # the button is pressed meanwhile
    await auto
    await hass.async_block_till_done()
    assert len(calls) == 1 and len(events) == 1


async def test_failed_refresh_does_not_block_the_next_one(hass: HomeAssistant, aioclient_mock):
    import asyncio

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    calls: list[int] = []
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, side_effect=_slow_detail([{}], calls, status=500))
    await asyncio.gather(coordinator.async_manual_refresh(), coordinator.async_manual_refresh())
    assert len(calls) == 1 and not coordinator.last_update_success
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await coordinator.async_manual_refresh()
    assert coordinator.last_update_success


async def test_station_pauses_after_errors_and_resumes_manually(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers import issue_registry as ir

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry(max_errors=2)
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=500)
    await coordinator.async_manual_refresh()
    assert not coordinator.paused and coordinator.consecutive_errors == 1
    await coordinator.async_manual_refresh()
    assert coordinator.paused
    assert ir.async_get(hass).async_get_issue(DOMAIN, "station_paused_123") is not None
    assert hass.states.get(eid(hass, "binary_sensor", "error_paused")).state == "on"
    calls = aioclient_mock.call_count
    await coordinator.async_auto_refresh()  # automatic refreshes are skipped while paused
    assert aioclient_mock.call_count == calls
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await coordinator.async_manual_refresh()  # a manual refresh works and resumes the station
    assert not coordinator.paused and coordinator.consecutive_errors == 0
    assert ir.async_get(hass).async_get_issue(DOMAIN, "station_paused_123") is None
    assert hass.states.get(eid(hass, "binary_sensor", "error_paused")).state == "off"


async def test_paused_station_is_retried_hourly_and_recovers(hass: HomeAssistant, aioclient_mock, freezer):
    from homeassistant.helpers import issue_registry as ir

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry(max_errors=2)
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=500)
    await coordinator.async_manual_refresh()
    await coordinator.async_manual_refresh()
    assert coordinator.paused
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "station_paused_123")
    assert issue.translation_placeholders["minutes"] == "60"

    calls = aioclient_mock.call_count
    await _advance(hass, freezer, 30)
    assert aioclient_mock.call_count == calls  # not yet
    await _advance(hass, freezer, 31)
    assert aioclient_mock.call_count == calls + 1  # first retry, still failing: stays paused
    assert coordinator.paused and coordinator.consecutive_errors == 3

    import time

    e.runtime_data.api._blocked_until = time.monotonic() + 10 * 3600  # whole API paused: the retry waits too
    calls = aioclient_mock.call_count
    await _advance(hass, freezer, 60)
    assert aioclient_mock.call_count == calls

    e.runtime_data.api._blocked_until = 0.0
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await _advance(hass, freezer, 60)
    assert aioclient_mock.call_count == 1 and not coordinator.paused and coordinator.consecutive_errors == 0
    assert ir.async_get(hass).async_get_issue(DOMAIN, "station_paused_123") is None
    await _advance(hass, freezer, 120)
    assert aioclient_mock.call_count == 1  # resumed: no more hourly retries (schedule is 'never')


async def test_success_of_one_station_keeps_the_error_state_of_another(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(f"{API_BASE}/chargestations/1", json=DETAIL)
    aioclient_mock.get(f"{API_BASE}/chargestations/2", status=500)
    stations = [{**STATION, "id": str(i), "name": f"Paal {i}"} for i in (1, 2)]
    e = MockConfigEntry(
        domain=DOMAIN, data={"api_key": "k", "stations": stations}, options={"max_errors": 5}, unique_id=DOMAIN
    )
    await setup(hass, e)
    a, b = e.runtime_data.coordinators["1"], e.runtime_data.coordinators["2"]
    await b.async_manual_refresh()
    await a.async_manual_refresh()
    assert a.consecutive_errors == 0 and b.consecutive_errors == 2 and b.backoff_remaining > 0
    assert e.runtime_data.api.consecutive_errors == 0  # the API itself answered fine for station 1


async def test_station_backs_off_after_an_error(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=500)
    await coordinator.async_manual_refresh()
    calls = aioclient_mock.call_count
    await coordinator.async_auto_refresh()  # still inside the backoff window
    assert aioclient_mock.call_count == calls


async def test_api_paused_skips_automatic_refresh(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    e.runtime_data.api._record_failure(retry_after=300)
    calls = aioclient_mock.call_count
    await coordinator.async_auto_refresh()
    assert aioclient_mock.call_count == calls
    assert hass.states.get(eid(hass, "sensor", "location")).state == "2/4 available"  # keeps the last data


# ---------------------------------------------------------------- event: charge point freed
async def test_changed_charge_point_events(hass: HomeAssistant, aioclient_mock):
    from pytest_homeassistant_custom_component.common import async_capture_events

    from custom_components.enbw_charging_stations.const import (
        EVENT_CHARGE_POINT_AVAILABLE,
        EVENT_CHARGE_POINT_OCCUPIED,
    )

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    freed_events = async_capture_events(hass, EVENT_CHARGE_POINT_AVAILABLE)
    taken_events = async_capture_events(hass, EVENT_CHARGE_POINT_OCCUPIED)
    points = DETAIL["chargePoints"]

    def variant(status):
        return {**DETAIL, "chargePoints": [points[0], {**points[1], "status": status}, *points[2:]]}

    async def refresh(payload, *, manual=False):
        aioclient_mock.clear_requests()
        aioclient_mock.get(DETAIL_URL, json=payload)
        if manual:
            await hass.services.async_call(
                "button", "press", {"entity_id": eid(hass, "button", "refresh")}, blocking=True
            )
        else:
            await coordinator.async_auto_refresh()
        await hass.async_block_till_done()

    # an automatic refresh fires too (nobody in the zone)
    await refresh(variant("AVAILABLE"))
    assert len(freed_events) == 1 and taken_events == []
    assert "persons" not in freed_events[0].data and freed_events[0].data["previous_status"] == "occupied"
    assert freed_events[0].data["changed_at"] is None  # no EnBW timestamp in this payload

    # and the other way round: occupied
    await refresh(DETAIL, manual=True)
    assert len(taken_events) == 1 and taken_events[0].data["charge_point"] == "Charge point 2 - 150kW"

    # unknown -> available counts, unknown -> occupied does not
    freed_events.clear()
    taken_events.clear()
    await refresh(variant("UNKNOWN"))
    await refresh(variant("AVAILABLE"))
    assert len(freed_events) == 1
    await refresh(variant("UNKNOWN"))
    await refresh(DETAIL)
    assert taken_events == []

    # with someone in the zone the event still names nobody
    freed_events.clear()
    hass.states.async_set("person.alice", "home", {"latitude": 52.3701, "longitude": 4.9001, "friendly_name": "Alice"})
    await hass.async_block_till_done(wait_background_tasks=True)
    await refresh(variant("AVAILABLE"))
    assert len(freed_events) == 1
    data = freed_events[0].data
    assert data["station_id"] == "123" and "persons" not in data
    assert data["available"] == 3 and data["total"] == 4
    assert hass.states.get(eid(hass, "event", "event")).attributes["event_type"] == "charge_point_available"

    # available -> available is skipped; out of service -> available fires
    freed_events.clear()
    await refresh(variant("AVAILABLE"))
    assert freed_events == []
    await refresh(variant("OUT_OF_SERVICE"))
    await refresh(variant("AVAILABLE"))
    assert len(freed_events) == 1


async def test_old_unique_ids_are_migrated_and_open_sensor_removed(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers import entity_registry as er

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    reg = er.async_get(hass)
    e.add_to_hass(hass)
    old = {
        "sensor": ["free_points", "distance_to_person", "nearby_count", "last_update", "station_id", "distance_m"],
        "binary_sensor": ["available", "paused", "open"],
        "select": ["zone_refresh", "zone_stop_after"],
        "switch": ["refresh_on_approach", "approach_only"],
        "number": ["proximity_radius"],
        "event": ["charge_point_event"],
    }
    for platform, keys in old.items():
        for key in keys:
            reg.async_get_or_create(platform, DOMAIN, f"123_{key}", config_entry=e)
    await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    for platform, keys in old.items():
        for key in keys:
            assert reg.async_get_entity_id(platform, DOMAIN, f"123_{key}") is None, (platform, key)
    for platform, key in [
        ("sensor", "points_available"),
        ("sensor", "data_timestamp"),
        ("binary_sensor", "availability"),
        ("binary_sensor", "error_paused"),
        ("select", "zone_refresh_interval"),
        ("switch", "zone_refresh"),
        ("event", "event"),
    ]:
        assert eid(hass, platform, key), (platform, key)
    assert eid(hass, "binary_sensor", "open") is None
    assert eid(hass, "sensor", "person_distance") is None  # the sensor is gone, also when it was registered before


async def test_entity_ids_start_with_prefix(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(hass, entry())
    ids = [s.entity_id for s in hass.states.async_all() if s.entity_id.split(".")[0] != "person"]
    assert ids and all(i.split(".", 1)[1].startswith("enbw_chargepoint_") for i in ids), ids


# ---------------------------------------------------------------- distance to nearest person and approach-only
async def test_nearest_person_distance_is_no_entity_but_stays_in_the_diagnostics(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    assert eid(hass, "sensor", "person_distance") is None
    hass.states.async_set("person.alice", "not_home", {"latitude": 53.0, "longitude": 6.0, "friendly_name": "Alice"})
    await hass.async_block_till_done(wait_background_tasks=True)
    proximity = (await async_get_config_entry_diagnostics(hass, e))["stations"]["station_1"]["proximity"]
    assert proximity["nearest_m"] > 50000 and proximity["nearest_entity"] == "person_1"  # anonymised


async def test_zone_refresh_only_while_approaching(hass: HomeAssistant, aioclient_mock, monkeypatch, freezer):
    await _zone_setup(hass, aioclient_mock, monkeypatch, approach_only=True)

    def at(lat: float):
        hass.states.async_set("person.alice", "not_home", {"latitude": lat, "longitude": 4.90})

    at(52.3772)  # about 800 m away, inside the 1000 m zone
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.call_count == 2  # entry refresh
    await _advance(hass, freezer, 5)
    assert aioclient_mock.call_count == 2  # standing still: no refresh
    at(52.3750)  # about 555 m: getting closer
    await hass.async_block_till_done(wait_background_tasks=True)
    await _advance(hass, freezer, 6)
    assert aioclient_mock.call_count == 3  # approaching since the last tick: the interval refresh happens
    await _advance(hass, freezer, 5)
    assert aioclient_mock.call_count == 3  # not getting closer any more: no refresh
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": eid(hass, "switch", "zone_refresh_approach")}, blocking=True
    )
    await _advance(hass, freezer, 5)
    assert aioclient_mock.call_count == 4  # approach-only off: refreshes as long as someone is in the zone


# ---------------------------------------------------------------- diagnostics
async def test_diagnostics_redacts_key_and_includes_raw_response(hass: HomeAssistant, aioclient_mock):

    from custom_components.enbw_charging_stations.diagnostics import (
        async_get_config_entry_diagnostics,
        async_get_device_diagnostics,
    )

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    diag = await async_get_config_entry_diagnostics(hass, e)
    assert diag["entry"]["data"]["api_key"] == "**REDACTED**"
    station = diag["stations"]["station_1"]
    assert station["raw_response"]["stationId"] == "**REDACTED**" and station["health"]["paused"] is False
    assert station["settings"]["zone_interval_min"] == 5 and "api" in diag
    assert diag["api"]["rate_limited"] is False and isinstance(diag["unrecognized_statuses"], list)
    device = station_device(hass, e)
    assert (await async_get_device_diagnostics(hass, e, device))["raw_response"]["stationId"] == "**REDACTED**"


async def test_diagnostics_hide_persons_and_coordinates(hass: HomeAssistant, aioclient_mock):
    """Diagnostics end up in public issues: no person entity ids, no coordinates."""
    import json

    from custom_components.enbw_charging_stations.diagnostics import async_get_config_entry_diagnostics

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry(persons=["person.alice"])
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    coordinator.set_proximity({"person.alice": 80}, 80, nearest_entity="person.alice")
    diag = await async_get_config_entry_diagnostics(hass, e)
    text = json.dumps(diag)
    assert "alice" not in text
    assert "52.37" not in text and "4.9" not in text
    assert diag["entry"]["options"]["persons"] == "**REDACTED**"
    proximity = diag["stations"]["station_1"]["proximity"]
    assert proximity["nearby"] == {"person_1": 80} and proximity["nearest_entity"] == "person_1"
    assert diag["stations"]["station_1"]["raw_response"]["stationId"] == "**REDACTED**"
    # nothing that pins down the station (and so where the user lives)
    for leak in ("Proefstraat", "Voorbeeldstad", '"123"', ": 123", "distance_m"):
        assert leak not in text.replace('"distance_m": "**REDACTED**"', ""), leak
    assert diag["stations"]["station_1"]["view"]["points"][0]["name"].startswith("Charge point")


async def test_map_marker_state_shows_availability(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(hass, entry())
    state = hass.states.get(eid(hass, "sensor", "location"))
    assert state.state == "2/4 available"  # the marker is a sensor, so the state is the availability text
    assert state.attributes["visual"] == "🅿️/⛔/🅿️/⚫" and state.attributes["available"] == 2
    assert state.attributes["latitude"] == 52.37  # still a working map marker
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=500)
    await hass.services.async_call("button", "press", {"entity_id": eid(hass, "button", "refresh")}, blocking=True)
    assert hass.states.get(eid(hass, "sensor", "location")).state == "Unknown"


async def test_backoff_does_not_clash_with_coordinator_base_class(hass: HomeAssistant, aioclient_mock):
    """Regression: our backoff once reused the base class attribute `_retry_after` (reset to None in its __init__)."""
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    assert isinstance(coordinator._backoff_until, float)
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=500)
    await coordinator.async_manual_refresh()
    assert coordinator._backoff_until > 0
    assert coordinator._retry_after is None  # the base class attribute is left alone
    await coordinator.async_auto_refresh()  # must not raise a TypeError while backing off


async def test_unload_removes_station_repair_issue(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers import issue_registry as ir

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry(max_errors=1)
    await setup(hass, e)
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=500)
    await e.runtime_data.coordinators["123"].async_manual_refresh()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "station_paused_123") is not None
    assert await hass.config_entries.async_unload(e.entry_id)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "station_paused_123") is None


async def test_startup_refresh_is_limited_to_five_concurrent_calls(hass: HomeAssistant, aioclient_mock):
    import asyncio

    active = peak = 0

    async def slow(method, url, data):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        from tests.test_integration import DETAIL as detail  # noqa: PLC0415

        return AiohttpClientMockResponse(method, url, json=detail)

    from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

    for sid in range(1, 13):
        aioclient_mock.get(f"{API_BASE}/chargestations/{sid}", side_effect=slow)
    stations = [{**STATION, "id": str(i), "name": f"Paal {i}"} for i in range(1, 13)]
    e = MockConfigEntry(domain=DOMAIN, data={"api_key": "k", "stations": stations}, unique_id=DOMAIN)
    await setup(hass, e)
    assert 1 < peak <= 5


async def test_refresh_service_and_stale_data(hass: HomeAssistant, aioclient_mock):
    from datetime import timedelta

    from homeassistant.util import dt as dt_util

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    assert hass.services.has_service(DOMAIN, "refresh")
    before = len(aioclient_mock.mock_calls)
    await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)  # no target: all stations
    assert len(aioclient_mock.mock_calls) == before + 1
    device = station_device(hass, e)
    await hass.services.async_call(DOMAIN, "refresh", {"device_id": device.id}, blocking=True)
    assert len(aioclient_mock.mock_calls) == before + 2
    await hass.services.async_call(DOMAIN, "refresh", {"device_id": "unknown"}, blocking=True)
    assert len(aioclient_mock.mock_calls) == before + 2  # other target: nothing refreshed

    coordinator = e.runtime_data.coordinators["123"]
    assert not coordinator.is_stale and coordinator.fresh_view
    coordinator.data["fetched"] = dt_util.utcnow() - timedelta(days=2)
    assert coordinator.is_stale and coordinator.fresh_view is None


async def test_removing_station_device_removes_the_station(hass: HomeAssistant, aioclient_mock):

    from custom_components.enbw_charging_stations import async_remove_config_entry_device

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    station_dev = station_device(hass, e)
    assert station_dev
    assert await async_remove_config_entry_device(hass, e, station_dev) is True
    assert e.options["stations"] == []


async def test_tracker_named_after_street_and_diagnostic_categories(hass: HomeAssistant, aioclient_mock):
    from homeassistant.const import EntityCategory
    from homeassistant.helpers import entity_registry as er

    aioclient_mock.get(DETAIL_URL, json={**DETAIL, "shortAddress": "Voorbeeldlaan 14, 1234AB Voorbeeldstad, NL"})
    e = entry()
    await setup(hass, e)
    reg = er.async_get(hass)
    tracker = reg.async_get(eid(hass, "sensor", "location"))
    assert tracker.entity_id == "sensor.enbw_chargepoint_proefstraat_location"
    # HA 2026.10+ puts the device name in front when it differs from the street ("Proefstraat Voorbeeldlaan 14")
    assert hass.states.get(tracker.entity_id).name.endswith("Voorbeeldlaan 14")
    for key in ("power_max", "connector_types"):
        assert reg.async_get(eid(hass, "sensor", key)).entity_category is EntityCategory.DIAGNOSTIC
    assert reg.async_get(eid(hass, "sensor", "connector_types")).disabled_by is not None


async def test_map_marker_logo_option_and_old_tracker_cleanup(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers import entity_registry as er

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    reg = er.async_get(hass)
    e.add_to_hass(hass)
    old = reg.async_get_or_create("device_tracker", DOMAIN, "123_location", config_entry=e)
    await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert reg.async_get(old.entity_id) is None  # the old device tracker is removed
    marker = eid(hass, "sensor", "location")
    assert hass.states.get(marker).attributes["entity_picture"].endswith("station_available_2.png")
    hass.config_entries.async_update_entry(e, options={**e.options, "map_logo": False})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "entity_picture" not in hass.states.get(eid(hass, "sensor", "location")).attributes


async def test_station_map_position_can_be_overridden_and_reset(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    assert hass.states.get(eid(hass, "sensor", "location")).attributes["latitude"] == 52.37

    async def edit(extra):
        r = await hass.config_entries.options.async_init(e.entry_id)
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "edit_station"})
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"station": "123"})
        assert r["step_id"] == "edit_details"
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"name": "Paal", "min_power": 0, **extra})
        assert r["type"] == "create_entry"
        await hass.async_block_till_done()

    # unchanged pin: no override stored
    await edit({"location": {"latitude": 52.37, "longitude": 4.90}})
    assert "lat_override" not in e.options["stations"][0]
    # moved pin: override stored and used by the map marker
    await edit({"location": {"latitude": 52.3705, "longitude": 4.9005}})
    assert e.options["stations"][0]["lat_override"] == 52.3705
    assert hass.states.get(eid(hass, "sensor", "location")).attributes["latitude"] == 52.3705
    # reset: back to the EnBW position
    await edit({"reset_location": True})
    assert "lat_override" not in e.options["stations"][0]
    assert hass.states.get(eid(hass, "sensor", "location")).attributes["latitude"] == 52.37


# ---------------------------------------------------------------- companion app activity
async def test_activity_filters_zone_and_fires_zone_event(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    zone = eid(hass, "event", "zone")
    events = []

    @callback
    def _record(event):
        new = event.data["new_state"]
        if event.data["entity_id"] == zone and new and new.attributes.get("event_type") == "person_entered":
            events.append(new.attributes)

    hass.bus.async_listen("state_changed", _record)

    phone = MockConfigEntry(domain="mobile_app")
    phone.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=phone.entry_id, identifiers={("mobile_app", "phone")}
    )
    reg = er.async_get(hass)
    reg.async_get_or_create("device_tracker", "mobile_app", "phone", device_id=device.id, suggested_object_id="phone")
    reg.async_get_or_create(
        "sensor", "mobile_app", "phone_detected_activity", device_id=device.id, suggested_object_id="phone_activity"
    )
    coords = {"latitude": 52.3701, "longitude": 4.9001, "friendly_name": "Alice"}
    person = {**coords, "device_trackers": ["device_tracker.phone"]}

    # walking: ignored
    hass.states.async_set("sensor.phone_activity", "walking")
    hass.states.async_set("person.alice", "home", person)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert events == [] and not _coord(hass).nearby

    # driving: counts and fires the event, also when only the activity changes (the person does not move)
    hass.states.async_set("sensor.phone_activity", "in_vehicle")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert list(_coord(hass).nearby) == ["person.alice"]
    assert len(events) == 1 and events[0]["activity"] == "in_vehicle"

    # sensor unavailable: the person counts as before
    hass.states.async_set("person.alice", "not_home", {**coords, "latitude": 53.0, "longitude": 6.0})
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set("sensor.phone_activity", "unavailable")
    hass.states.async_set("person.alice", "home", person)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert list(_coord(hass).nearby) == ["person.alice"] and len(events) == 2

    # a parked car reports "still": that counts too (only walking, running and cycling are ignored)
    hass.states.async_set("person.alice", "not_home", {**coords, "latitude": 53.0, "longitude": 6.0})
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.states.async_set("sensor.phone_activity", "still")
    hass.states.async_set("person.alice", "home", person)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert list(_coord(hass).nearby) == ["person.alice"] and len(events) == 3 and events[2]["activity"] == "still"


async def test_stale_check_runs_in_the_event_loop(hass: HomeAssistant, aioclient_mock, freezer, caplog):
    """Regression: the 15-minute stale check wrote state from a worker thread (HA reports that as an error)."""
    from datetime import timedelta

    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(hass, entry())
    freezer.tick(timedelta(days=2))  # the data is now stale, so the check updates the listeners
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(eid(hass, "sensor", "location")).state == "Unknown"
    assert "thread other than the event loop" not in caplog.text


# ---------------------------------------------------------------- typos in street names
def _doc(name: str) -> dict:
    return {"response": {"docs": [{"weergavenaam": name, "centroide_ll": "POINT(4.90 52.37)", "type": "weg"}]}}


async def test_geocode_corrects_a_typo_with_the_spellchecker(hass: HomeAssistant, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.enbw_charging_stations.api import EnbwApi

    aioclient_mock.get(PDOK_URL, params={"q": "Voorbeeldlan"}, json={"response": {"docs": []}})
    aioclient_mock.get(
        PDOK_SUGGEST_URL,
        json={"spellcheck": {"collations": ["collation", {"collationQuery": "voorbeeldlaan", "hits": 40}]}},
    )
    aioclient_mock.get(PDOK_URL, params={"q": "voorbeeldlaan"}, json=_doc("Voorbeeldlaan, Voorbeeldstad"))
    api = EnbwApi(async_get_clientsession(hass), "k")
    assert await api.async_geocode("Voorbeeldlan") == (52.37, 4.90, "Voorbeeldlaan, Voorbeeldstad")


def test_spellcheck_parsing_and_plausibility():
    from custom_components.enbw_charging_stations.api import looks_like, parse_spellcheck

    sc = {
        "suggestions": ["voorbeeldlan", {"numFound": 2, "suggestion": ["voorbeeldlaan", "voorbeeldweg"]}],
        "collations": [
            "collation",
            {"collationQuery": "voorbeeldweg", "hits": 3},
            "collation",
            {"collationQuery": "voorbeeldlaan", "hits": 40},
        ],
    }
    assert parse_spellcheck(sc, "Voorbeeldlan") == ["voorbeeldlaan", "voorbeeldweg"]
    assert parse_spellcheck(None, "x") == [] and parse_spellcheck("junk", "x") == []
    assert looks_like("Voorbeeldlan", "Voorbeeldlaan, Voorbeeldstad")  # one letter off
    assert looks_like("Proef", "Proefstraat 20, Voorbeeldstad")  # incomplete word
    assert not looks_like("Voorbeeldlan", "Voorbeeldweg, Voorbeeldstad")
    assert looks_like("Proefstraat 20", "Proefstraat 20, Voorbeeldstad")


async def test_proximity_builds_one_snapshot_per_state_change(hass: HomeAssistant, aioclient_mock, monkeypatch):
    from custom_components.enbw_charging_stations.proximity import ProximityTracker

    for sid in (1, 2, 3):
        aioclient_mock.get(f"{API_BASE}/chargestations/{sid}", json=DETAIL)
    stations = [{**STATION, "id": str(i), "name": f"Paal {i}"} for i in (1, 2, 3)]
    e = MockConfigEntry(
        domain=DOMAIN,
        data={"api_key": "k", "stations": stations},
        options={"persons": ["person.alice"]},
        unique_id=DOMAIN,
    )
    await setup(hass, e)
    counts = {"positions": 0, "activity": 0}
    positions, activity = ProximityTracker._positions, ProximityTracker.activity

    def count_positions(self):
        counts["positions"] += 1
        return positions(self)

    def count_activity(self, person):
        counts["activity"] += 1
        return activity(self, person)

    monkeypatch.setattr(ProximityTracker, "_positions", count_positions)
    monkeypatch.setattr(ProximityTracker, "activity", count_activity)
    hass.states.async_set("person.alice", "home", {"latitude": 52.3701, "longitude": 4.9001})
    await hass.async_block_till_done()
    assert counts == {"positions": 1, "activity": 1}  # three stations in range, one lookup each
    assert all(c.nearby == {"person.alice": 13} for c in e.runtime_data.coordinators.values())


async def test_activity_sensor_added_later_is_found(hass: HomeAssistant, aioclient_mock):
    """The person -> activity sensor cache is refreshed when the entity registry changes."""
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    phone = MockConfigEntry(domain="mobile_app")
    phone.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=phone.entry_id, identifiers={("mobile_app", "phone")}
    )
    reg = er.async_get(hass)
    reg.async_get_or_create("device_tracker", "mobile_app", "phone", device_id=device.id, suggested_object_id="phone")
    person = {"latitude": 52.3701, "longitude": 4.9001, "device_trackers": ["device_tracker.phone"]}
    hass.states.async_set("person.alice", "home", person)
    await hass.async_block_till_done()
    coordinator = e.runtime_data.coordinators["123"]
    assert "person.alice" in coordinator.nearby  # no activity sensor yet: counts

    reg.async_get_or_create(
        "sensor", "mobile_app", "phone_detected_activity", device_id=device.id, suggested_object_id="phone_activity"
    )
    hass.states.async_set("sensor.phone_activity", "walking")
    await hass.async_block_till_done()
    assert coordinator.nearby == {}  # the new sensor is used right away


# ---------------------------------------------------------------- privacy: persons are opt-in
async def test_no_persons_selected_means_no_zone(hass: HomeAssistant, aioclient_mock):
    """Nobody selected: nobody is followed, and there is no zone event entity (a leftover one is removed)."""
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    reg = er.async_get(hass)
    e = entry(persons=[])
    e.add_to_hass(hass)
    reg.async_get_or_create("event", DOMAIN, "123_zone", config_entry=e)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert reg.async_get_entity_id("event", DOMAIN, "123_zone") is None
    hass.states.async_set("person.alice", "home", {"latitude": 52.3701, "longitude": 4.9001})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert _coord(hass).nearby == {}


async def test_only_selected_persons_count(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(hass, entry(persons=["person.alice"]))
    near = {"latitude": 52.3701, "longitude": 4.9001}
    hass.states.async_set("person.alice", "home", near)
    hass.states.async_set("person.bob", "home", near)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert list(_coord(hass).nearby) == ["person.alice"]


async def test_debug_log_names_no_persons(hass: HomeAssistant, aioclient_mock, caplog):
    import logging

    caplog.set_level(logging.DEBUG, logger="custom_components.enbw_charging_stations")
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(hass, entry())
    hass.states.async_set("person.alice", "home", {"latitude": 52.3701, "longitude": 4.9001})
    await hass.async_block_till_done(wait_background_tasks=True)
    # only the integration's own lines: older Home Assistant versions log every state change at debug level
    ours = "\n".join(
        r.getMessage() for r in caplog.records if r.name.startswith("custom_components.enbw_charging_stations")
    )
    assert "Visit at 123 starts (in zone=1" in ours
    assert "person.alice" not in ours
