"""1.2.0: vanished station vs moved API, clusters in busy areas, operator, status change time per charge point."""

import logging
from datetime import UTC, datetime

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, mock_restore_cache

from custom_components.enbw_charging_stations.api import EnbwApi
from custom_components.enbw_charging_stations.const import (
    API_BASE,
    DOMAIN,
    MAX_SPLIT_REQUESTS,
)
from custom_components.enbw_charging_stations.diagnostics import async_get_config_entry_diagnostics
from custom_components.enbw_charging_stations.parser import build_view, evse_operator_id, operator_name

from .test_integration import DETAIL_URL, LIST_RE, STATION, eid, entry, setup
from .test_parser import DETAIL


def _issue(hass, issue_id):
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


# ---- vanished station or moved API
async def test_vanished_station_gets_its_own_repair_and_log(hass: HomeAssistant, aioclient_mock, caplog):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=404)
    aioclient_mock.get(LIST_RE, json=[])  # the area search works: only this station is gone
    with caplog.at_level(logging.WARNING):
        await coordinator.async_manual_refresh()
    assert coordinator.gone
    issue = _issue(hass, "station_gone_123")
    assert issue is not None and issue.translation_key == "station_gone"
    assert issue.translation_placeholders == {"name": "Proefstraat", "station_id": "123"}
    assert _issue(hass, "api_moved") is None and not e.runtime_data.api.api_moved
    assert "no longer knows station Proefstraat" in caplog.text

    diag = await async_get_config_entry_diagnostics(hass, e)
    assert diag["stations"]["123"]["health"]["gone"] is True and diag["api"]["api_moved"] is False

    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, json=DETAIL)  # EnBW knows the station again
    await coordinator.async_manual_refresh()
    assert not coordinator.gone and _issue(hass, "station_gone_123") is None


async def test_gone_station_that_pauses_has_no_second_notice(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry(max_errors=1)
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=404)
    aioclient_mock.get(LIST_RE, json=[])
    await coordinator.async_manual_refresh()
    assert coordinator.paused and coordinator.gone
    assert _issue(hass, "station_gone_123") is not None
    assert _issue(hass, "station_paused_123") is None


async def test_moved_api_gets_one_global_repair_and_no_station_notice(hass: HomeAssistant, aioclient_mock, caplog):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry(max_errors=1)
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    api = e.runtime_data.api
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=404)
    aioclient_mock.get(LIST_RE, status=404)  # the area search is gone too: the API moved
    with caplog.at_level(logging.WARNING):
        await coordinator.async_manual_refresh()
    assert api.api_moved and not coordinator.gone
    issue = _issue(hass, "api_moved")
    assert issue is not None and issue.translation_key == "api_moved"
    assert _issue(hass, "station_gone_123") is None and _issue(hass, "station_paused_123") is None
    assert "moved or changed its API" in caplog.text
    assert (await async_get_config_entry_diagnostics(hass, e))["api"]["api_moved"] is True

    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, json=DETAIL)  # the API answers again
    await coordinator.async_manual_refresh()
    assert not api.api_moved and _issue(hass, "api_moved") is None


async def test_not_found_without_a_verdict_is_a_normal_error(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry(max_errors=1)
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=404)
    aioclient_mock.get(LIST_RE, status=500)  # cannot tell whether the station or the API is the problem
    await coordinator.async_manual_refresh()
    assert not coordinator.gone and not e.runtime_data.api.api_moved
    assert coordinator.paused and _issue(hass, "station_paused_123") is not None


async def test_one_check_serves_all_stations(hass: HomeAssistant, aioclient_mock):
    stations = [STATION, {**STATION, "id": "124", "name": "Stationsplein"}]
    e = MockConfigEntry(domain=DOMAIN, data={"api_key": "k", "stations": stations}, unique_id=DOMAIN)
    aioclient_mock.get(f"{API_BASE}/chargestations/123", json=DETAIL)
    aioclient_mock.get(f"{API_BASE}/chargestations/124", json=DETAIL)
    await setup(hass, e)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{API_BASE}/chargestations/123", status=404)
    aioclient_mock.get(f"{API_BASE}/chargestations/124", status=404)
    aioclient_mock.get(LIST_RE, json=[])
    for c in e.runtime_data.coordinators.values():
        await c.async_manual_refresh()
    lists = [call for call in aioclient_mock.mock_calls if "fromLat" in str(call[1])]
    assert len(lists) == 1  # one area search for both stations
    assert _issue(hass, "station_gone_123") is not None and _issue(hass, "station_gone_124") is not None


async def test_unload_removes_gone_and_moved_notices(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, status=404)
    aioclient_mock.get(LIST_RE, json=[])
    await e.runtime_data.coordinators["123"].async_manual_refresh()
    assert _issue(hass, "station_gone_123") is not None
    assert await hass.config_entries.async_unload(e.entry_id)
    assert _issue(hass, "station_gone_123") is None


# ---- clusters in a busy area
WORLD = {  # one station in each quarter of the searched box
    "1": (52.3670, 4.8950),
    "2": (52.3730, 4.8950),
    "3": (52.3670, 4.9050),
    "4": (52.3730, 4.9050),
}


def _fake_get(requests, *, always_cluster=False):
    """An API that returns one cluster entry (no stationId) for a box with several stations."""

    async def fake(self, path, params=None, *, auto=False):
        south, north = float(params["fromLat"]), float(params["toLat"])
        west, east = float(params["fromLon"]), float(params["toLon"])
        requests.append((south, north, west, east))
        inside = {k: v for k, v in WORLD.items() if south <= v[0] <= north and west <= v[1] <= east}
        if always_cluster or len(inside) > 1:
            if not inside:
                return []
            lat = sum(v[0] for v in inside.values()) / len(inside)
            lon = sum(v[1] for v in inside.values()) / len(inside)
            return [{"lat": lat, "lon": lon, "count": len(inside)}]
        return [{"stationId": int(k), "lat": v[0], "lon": v[1]} for k, v in inside.items()]

    return fake


async def test_clusters_are_split_into_stations(monkeypatch):
    requests: list[tuple[float, float, float, float]] = []
    monkeypatch.setattr(EnbwApi, "_get", _fake_get(requests))
    api = EnbwApi(None, "k")
    found = await api.async_list(52.3700, 4.9000, 500)
    assert sorted(s["stationId"] for s in found) == [1, 2, 3, 4]
    assert len(requests) == 5  # the whole box, then its four quarters


async def test_cluster_splitting_can_be_switched_off_and_is_capped(monkeypatch):
    requests: list[tuple[float, float, float, float]] = []
    monkeypatch.setattr(EnbwApi, "_get", _fake_get(requests))
    api = EnbwApi(None, "k")
    assert await api.async_list(52.3700, 4.9000, 500, split=False) == []  # a cluster is not a station
    assert len(requests) == 1

    requests.clear()
    monkeypatch.setattr(EnbwApi, "_get", _fake_get(requests, always_cluster=True))
    await api.async_list(52.3700, 4.9000, 500)  # never resolves: stops at the request budget
    assert len(requests) <= 1 + MAX_SPLIT_REQUESTS


# ---- operator
def test_operator_code_from_evse_id():
    assert evse_operator_id("DE*ENB*E123456") == "DE*ENB"
    assert evse_operator_id("nl*xyz*e5") == "NL*XYZ"
    assert evse_operator_id("DEENBE12345") == "DE*ENB"
    assert evse_operator_id("A") is None and evse_operator_id(None) is None and evse_operator_id("+49*123") is None


def test_operator_name_when_enbw_sends_one():
    assert operator_name({"operatorName": " Voorbeeld Laden "}) == "Voorbeeld Laden"
    assert operator_name({"operator": {"name": "Alice Energie"}}) == "Alice Energie"
    assert operator_name({"operator": {"id": 5}}) is None and operator_name({}) is None


def test_view_has_operator_fields():
    detail = {
        **DETAIL,
        "operator": {"name": "Voorbeeld Laden"},
        "chargePoints": [
            {"evseId": "NL*XYZ*E1", "status": "AVAILABLE", "connectors": []},
            {"evseId": "NL*XYZ*E2", "status": "OCCUPIED", "connectors": []},
            {"evseId": "DE*ENB*E3", "status": "AVAILABLE", "connectors": []},
        ],
    }
    view = build_view(detail)
    assert view["operator"] == "Voorbeeld Laden" and view["operator_id"] == "DE*ENB, NL*XYZ"
    plain = build_view(DETAIL)
    assert plain["operator"] is None and plain["operator_id"] is None


async def test_operator_sensor_and_map_attributes(hass: HomeAssistant, aioclient_mock):
    detail = {**DETAIL, "chargePoints": [{**p, "evseId": f"NL*XYZ*E{i}"} for i, p in enumerate(DETAIL["chargePoints"])]}
    aioclient_mock.get(DETAIL_URL, json=detail)
    await setup(hass, entry())
    sensor = hass.states.get(eid(hass, "sensor", "operator"))
    assert sensor.state == "NL*XYZ" and sensor.attributes["operator_id"] == "NL*XYZ"
    assert er.async_get(hass).async_get(sensor.entity_id).entity_category.value == "diagnostic"
    marker = hass.states.get(eid(hass, "sensor", "location"))
    assert marker.attributes["operator_id"] == "NL*XYZ" and marker.attributes["operator"] is None


async def test_operator_name_is_preferred_over_the_code(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json={**DETAIL, "operatorName": "Voorbeeld Laden"})
    await setup(hass, entry())
    assert hass.states.get(eid(hass, "sensor", "operator")).state == "Voorbeeld Laden"


# ---- status change time per charge point
def _point_state(hass, evse):
    ent_id = er.async_get(hass).async_get_entity_id("binary_sensor", DOMAIN, f"123_point_{evse}")
    return hass.states.get(ent_id)


async def test_status_changed_at_is_set_when_a_refresh_sees_a_change(hass: HomeAssistant, aioclient_mock, freezer):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    assert _point_state(hass, "B").attributes["status_changed_at"] is None  # nothing seen to change yet

    changed = {**DETAIL, "chargePoints": [{**p} for p in DETAIL["chargePoints"]]}
    changed["chargePoints"][1]["status"] = "AVAILABLE"  # B: occupied -> available
    aioclient_mock.clear_requests()
    aioclient_mock.get(DETAIL_URL, json=changed)
    freezer.move_to(datetime(2026, 12, 5, 8, 30, tzinfo=UTC))
    await e.runtime_data.coordinators["123"].async_manual_refresh()
    await hass.async_block_till_done()
    b = _point_state(hass, "B")
    assert b.attributes["status"] == "available"
    assert b.attributes["status_changed_at"] == "2026-12-05T08:30:00+00:00"
    assert _point_state(hass, "A").attributes["status_changed_at"] is None  # unchanged


async def test_status_changed_at_is_restored_while_the_status_is_the_same(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    ent_id = "binary_sensor.enbw_chargepoint_proefstraat_point_2"
    mock_restore_cache(
        hass,
        [
            State(ent_id, "on", {"status": "occupied", "status_changed_at": "2026-12-04T10:00:00+00:00"}),
            State(
                "binary_sensor.enbw_chargepoint_proefstraat_point_1",
                "off",
                {"status": "occupied", "status_changed_at": "2026-12-04T09:00:00+00:00"},  # changed during downtime
            ),
        ],
    )
    await setup(hass, entry())
    assert hass.states.get(ent_id).attributes["status_changed_at"] == "2026-12-04T10:00:00+00:00"
    point_1 = hass.states.get("binary_sensor.enbw_chargepoint_proefstraat_point_1")
    assert point_1.attributes["status_changed_at"] is None  # status differs from before the restart: unknown


def test_status_since_comes_from_the_api_timestamp():
    detail = {**DETAIL, "chargePoints": [{**p} for p in DETAIL["chargePoints"]]}
    detail["chargePoints"][0]["state"] = {"updatedAt": 1796384312123, "value": "OCCUPIED"}
    detail["chargePoints"][1]["state"] = {"updatedAt": "garbage"}
    points = build_view(detail)["all_points"]
    assert points[0]["status_since"] == datetime.fromtimestamp(1796384312, UTC).isoformat()
    assert points[1]["status_since"] is None


async def test_status_changed_at_prefers_the_api_timestamp(hass: HomeAssistant, aioclient_mock):
    detail = {**DETAIL, "chargePoints": [{**p} for p in DETAIL["chargePoints"]]}
    detail["chargePoints"][0]["state"] = {"updatedAt": 1796384312123, "value": "OCCUPIED"}
    aioclient_mock.get(DETAIL_URL, json=detail)
    await setup(hass, entry())
    expected = datetime.fromtimestamp(1796384312, UTC).isoformat()
    assert _point_state(hass, "A").attributes["status_changed_at"] == expected
    assert _point_state(hass, "B").attributes["status_changed_at"] is None  # no timestamp: observed fallback


# ---- 1.3.0: events from EnBW's change time, last-change sensor, event availability
def _with_state(status, updated_at):
    detail = {**DETAIL, "chargePoints": [{**p} for p in DETAIL["chargePoints"]]}
    detail["chargePoints"][1]["status"] = status
    detail["chargePoints"][1]["state"] = {"updatedAt": updated_at, "value": status}
    return detail


async def test_event_carries_enbw_change_time_and_catches_a_cycle(hass: HomeAssistant, aioclient_mock):
    from pytest_homeassistant_custom_component.common import async_capture_events

    from custom_components.enbw_charging_stations.const import (
        EVENT_CHARGE_POINT_AVAILABLE,
        EVENT_CHARGE_POINT_OCCUPIED,
    )

    aioclient_mock.get(DETAIL_URL, json=_with_state("OCCUPIED", 1796384312000))
    e = entry()
    await setup(hass, e)
    coordinator = e.runtime_data.coordinators["123"]
    freed = async_capture_events(hass, EVENT_CHARGE_POINT_AVAILABLE)
    taken = async_capture_events(hass, EVENT_CHARGE_POINT_OCCUPIED)

    async def refresh(payload):
        aioclient_mock.clear_requests()
        aioclient_mock.get(DETAIL_URL, json=payload)
        await coordinator.async_auto_refresh()
        await hass.async_block_till_done()

    await refresh(_with_state("AVAILABLE", 1796390000000))
    assert len(freed) == 1
    assert freed[0].data["changed_at"] == datetime.fromtimestamp(1796390000, UTC).isoformat()

    await refresh(_with_state("AVAILABLE", 1796390000000))  # nothing new
    assert len(freed) == 1

    # free, taken and freed again between two refreshes: same status, newer time
    await refresh(_with_state("AVAILABLE", 1796395000000))
    assert len(freed) == 2 and taken == []

    await refresh(_with_state("OCCUPIED", 1796396000000))
    assert len(taken) == 1


async def test_last_status_change_sensor_is_the_newest_change(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=_with_state("OCCUPIED", 1796384312000))
    e = entry()
    await setup(hass, e)
    state = hass.states.get(eid(hass, "sensor", "last_status_change"))
    assert state is not None
    assert dt_util.parse_datetime(state.state) == datetime.fromtimestamp(1796384312, UTC)


async def test_event_entity_is_unavailable_outside_the_zone(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(hass, entry())
    event_id = eid(hass, "event", "event")
    assert hass.states.get(event_id).state == "unavailable"  # nobody nearby
    hass.states.async_set("person.alice", "home", {"latitude": 52.3701, "longitude": 4.9001, "friendly_name": "Alice"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(event_id).state != "unavailable"
    hass.states.async_set("person.alice", "away", {"latitude": 53.0, "longitude": 6.0, "friendly_name": "Alice"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(event_id).state == "unavailable"


async def test_event_entity_stays_available_with_a_refresh_schedule(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    e = entry()
    await setup(hass, e)
    event_id = eid(hass, "event", "event")
    coordinator = e.runtime_data.coordinators["123"]
    assert hass.states.get(event_id).state == "unavailable"  # schedule "never", nobody nearby
    coordinator.set_schedule("hourly")  # data now arrives without anyone in the zone
    await hass.async_block_till_done()
    assert hass.states.get(event_id).state != "unavailable"
    coordinator.set_schedule("never")
    await hass.async_block_till_done()
    assert hass.states.get(event_id).state == "unavailable"


# ---- 1.3.0: slimmer entity set
async def test_duplicate_entities_are_disabled_by_default(hass: HomeAssistant, aioclient_mock):
    aioclient_mock.get(DETAIL_URL, json=DETAIL)
    await setup(hass, entry(), real_defaults=True)
    reg = er.async_get(hass)
    for platform, key in [
        ("sensor", "points_available"),
        ("sensor", "availability_visual"),
        ("sensor", "points_fetched"),
        ("sensor", "id"),
        ("binary_sensor", "availability"),
    ]:
        assert reg.async_get(eid(hass, platform, key)).disabled_by is not None, key
        assert hass.states.get(eid(hass, platform, key)) is None, key
    for platform, key in [
        ("sensor", "location"),
        ("sensor", "operator"),
        ("sensor", "last_status_change"),
        ("sensor", "person_nearby"),
        ("binary_sensor", "point_A"),
        ("event", "event"),
    ]:
        assert reg.async_get(eid(hass, platform, key)).disabled_by is None, key
