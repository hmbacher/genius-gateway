"""What the REST API keeps of a smoke detector: every field round-trips, odd values are handled, invalid ones
refused, the order can be changed - and what Home Assistant shows of it.

Taken over from tests/test_ha_integration.py, without its way of working: one made-up smoke detector at a time
is added, changed and deleted on its own - the device list is never replaced as a whole.
"""
import time

import pytest

from bench import haid, testdata
from bench.cleanup import remove_test_data
from bench.testdata import RM_FM_BASIS_X

pytestmark = pytest.mark.device

DEVICE = 900241
LOCATION = "Regression Fields"
DEVICES = "/rest/gateway-devices"


def read_out(device_id=DEVICE, location=LOCATION, **smoke_detector):
    """A read-out detector with an FM Basis X module, smoke detector fields overridden by keyword."""
    device = testdata.read_out_detector(device_id, location, RM_FM_BASIS_X, testdata.TEST_LINE, "A", 0)
    device["smokeDetector"].update(smoke_detector)
    return device


@pytest.fixture(scope="module")
def locations(dev_gg, ha_or_none):
    """Locations the tests used - Home Assistant areas of these names are removed with the detectors."""
    used = {LOCATION}
    yield used
    remove_test_data(dev_gg, ha_or_none, sorted(used))


@pytest.fixture
def put(dev_gg, locations):
    """Store a smoke detector and read it back: put(device) -> the detector as the gateway keeps it.
    put(device, fresh=True) deletes a detector of that ID first: the values of a readout are only taken
    over with a new readout (see test_readout_values_change_only_with_a_new_readout)."""
    def _put(device, fresh=False):
        # up to v1.7.0 a location that is null or missing became the word "null", and an area of Home Assistant
        locations.add(device.get("location") or "null")
        if fresh and dev_gg.device(device["id"]) is not None:
            dev_gg.delete_device(device["id"])
            time.sleep(0.5)
        r = dev_gg.request("PUT", DEVICES + "/device", json=device, timeout=20)
        assert r.status_code == 200, "HTTP %d %s" % (r.status_code, r.text[:200])
        time.sleep(0.3)
        return dev_gg.device(device["id"])
    return _put


def number(section, key):
    """A number of a smoke detector or radio module section; the gateway leaves out zero values."""
    return section.get(key, 0)


# -- round trips ----------------------------------------------------------------------------------------


def test_read_out_detector_round_trips(put):
    sent = read_out(deinstallationCount=7, alarmCountTotal=12, alarmCountLast3Months=3, hoursInStorageMode=9,
                    driftState=2)
    got = put(sent, fresh=True)
    assert (got["location"], got["registration"], got["readoutTime"], got["readoutProtocolVersion"]) == \
        (LOCATION, 3, sent["readoutTime"], 2)
    for key in ("model", "sn", "productionDate", "lastSelftest"):
        assert got["smokeDetector"][key] == sent["smokeDetector"][key], key
    for key in ("deinstallationCount", "alarmCountTotal", "alarmCountLast3Months", "hoursInStorageMode", "driftState"):
        assert number(got["smokeDetector"], key) == sent["smokeDetector"][key], key
    for key in ("model", "sn", "lineId", "lineCharacter", "lineNumber"):
        assert got["radioModule"][key] == sent["radioModule"][key], key


@pytest.mark.parametrize("location", ["Room-01 (2nd Floor) [North]", "Küche Über Erdgeschoss", ""],
                         ids=["special ASCII", "umlauts", "empty"])
def test_location_round_trips(put, location):
    assert put(fresh=True, device=read_out(location=location))["location"] == location


def test_edited_location_replaces_the_old_one(put):
    put(fresh=True, device=read_out(location="Regression Before Edit"))
    assert put(read_out(location="Regression After Edit"))["location"] == "Regression After Edit"


def test_readout_values_change_only_with_a_new_readout(put):
    """An edit with the same readout time keeps the values of that readout; a newer readout replaces them."""
    put(fresh=True, device=read_out(driftState=2, deinstallationCount=1))
    assert number(put(read_out(driftState=5, deinstallationCount=4))["smokeDetector"], "driftState") == 2
    newer = read_out(driftState=5, deinstallationCount=4)
    newer["readoutTime"] = "2026-06-01T09:00:00.000Z"
    got = put(newer)
    assert got["readoutTime"] == "2026-06-01T09:00:00.000Z"
    assert (number(got["smokeDetector"], "driftState"), number(got["smokeDetector"], "deinstallationCount")) == (5, 4)


@pytest.mark.parametrize("value", [0, 1, 2, 4, 128, 255, 32768, 65535])
def test_warranty_flags_round_trip(put, value):
    assert number(put(fresh=True, device=read_out(warrantyFlags=value))["smokeDetector"], "warrantyFlags") == value


@pytest.mark.parametrize("value", range(8))
def test_drift_state_round_trips(put, value):
    assert number(put(fresh=True, device=read_out(driftState=value))["smokeDetector"], "driftState") == value


@pytest.mark.parametrize("model", [0, 1, 2, 3], ids=["Genius H", "Genius Hx", "Genius Plus", "Genius Plus X"])
def test_smoke_detector_models_round_trip(put, model):
    assert put(fresh=True, device=read_out(model=model))["smokeDetector"]["model"] == model


@pytest.mark.parametrize("model", [0, 1, 2, 3, 4, 5])
def test_radio_module_models_round_trip(put, model):
    device = read_out()
    device["radioModule"].update(model=model, sn=0 if model == 0 else device["radioModule"]["sn"])
    got = put(device, fresh=True)["radioModule"]
    assert (got["model"], got["sn"]) == (model, device["radioModule"]["sn"])


def test_radio_state_mask_round_trips(put):
    device = read_out()
    device["radioModule"]["radioStateMask"] = 255
    assert put(device, fresh=True)["radioModule"]["radioStateMask"] == 255


@pytest.mark.parametrize("value", [0, 50, 100])
def test_radio_interference_round_trips(put, value):
    device = read_out()
    device["radioModule"]["radioInterference"] = float(value)
    assert number(put(device, fresh=True)["radioModule"], "radioInterference") == value


@pytest.mark.parametrize("value", [0, 1, 255])
def test_readout_protocol_version_round_trips(put, value):
    device = read_out()
    device["readoutProtocolVersion"] = value
    assert put(device, fresh=True).get("readoutProtocolVersion", 0) == value


def test_old_readout_date_round_trips(put):
    device = read_out()
    device["readoutTime"] = "2024-01-10T08:00:00.000Z"
    assert put(device, fresh=True)["readoutTime"] == "2024-01-10T08:00:00.000Z"


def test_valid_line_setting_round_trips(put):
    device = read_out()
    device["radioModule"].update(lineCharacter="F", lineNumber=3)
    got = put(device, fresh=True)["radioModule"]
    assert (got["lineCharacter"], got["lineNumber"]) == ("F", 3)


# -- odd and invalid values -------------------------------------------------------------------------------


@pytest.mark.parametrize("character", ["Z", "!", "1"])
def test_invalid_line_character_is_dropped(put, character):
    device = read_out()
    device["radioModule"]["lineCharacter"] = character
    assert put(device, fresh=True)["radioModule"].get("lineCharacter") in (None, "", 0, "0")


def test_negative_radio_interference_is_clamped(put):
    device = read_out()
    device["radioModule"]["radioInterference"] = -5.5
    assert number(put(device, fresh=True)["radioModule"], "radioInterference") >= 0


def test_registration_is_not_changed_by_an_edit(put):
    put(fresh=True, device=read_out())
    edited = read_out(location="Regression Fields Edited")
    edited["registration"] = 2
    assert put(edited)["registration"] == 3


@pytest.mark.parametrize("model", [-999, 99])
def test_out_of_range_model_is_stored_without_harm(put, model):
    assert put(fresh=True, device=read_out(model=model)) is not None


def test_invalid_dates_are_not_taken_for_dates(put):
    device = read_out()
    device["readoutTime"] = "not-a-date"
    device["smokeDetector"]["productionDate"] = "2022/01/15"
    got = put(device, fresh=True)
    assert not (got.get("readoutTime") or "").startswith("2026-")


def test_date_without_time_is_accepted(put):
    device = read_out()
    device["smokeDetector"]["productionDate"] = "2022-01-15"
    assert put(device, fresh=True) is not None


def test_unknown_fields_are_ignored(put):
    device = read_out(location="Regression Extra Fields")
    device.update(unknownFoo="bar", futureField=42)
    got = put(device, fresh=True)
    assert got["location"] == "Regression Extra Fields" and "unknownFoo" not in got


def test_missing_sections_get_defaults(dev_gg, put):
    """Without smokeDetector and radioModule both are unknown (model -1, no serial)."""
    got = put({"id": DEVICE + 1, "location": LOCATION, "isAlarming": False, "registration": 2})
    assert got["smokeDetector"].get("model", -1) == -1 and got["smokeDetector"].get("sn", 0) == 0
    assert got["radioModule"].get("model", -1) == -1
    dev_gg.delete_device(DEVICE + 1)


def without_readout(device_id, **fields):
    return dict({"id": device_id, "isAlarming": False, "registration": 2,
                 "smokeDetector": {"model": 3, "sn": testdata.detector(device_id, "")["smokeDetector"]["sn"]},
                 "radioModule": {"model": 4, "sn": testdata.detector(device_id, "")["radioModule"]["sn"]}}, **fields)


@pytest.mark.parametrize("fields", [{"location": None}, {}], ids=["null", "missing"])
def test_no_location_is_accepted_and_is_no_location(dev_gg, put, fields):
    """Up to v1.7.0 the smoke detector got the location "null" - and Home Assistant an area of that name."""
    got = put(without_readout(DEVICE + 2, **fields), fresh=True)
    assert got is not None and got["location"] == ""
    dev_gg.delete_device(DEVICE + 2)


@pytest.mark.parametrize("fields", [{"location": None}, {}], ids=["null", "missing"])
def test_change_without_a_location_keeps_the_location(dev_gg, put, fields):
    """Up to v1.7.0 it replaced the location by "null"."""
    put(without_readout(DEVICE + 2, location="Regression Kept Location"), fresh=True)
    assert put(without_readout(DEVICE + 2, **fields))["location"] == "Regression Kept Location"
    assert put(without_readout(DEVICE + 2, location=""))["location"] == "", "an empty text does clear it"
    dev_gg.delete_device(DEVICE + 2)


def test_id_zero_is_refused(dev_gg):
    assert dev_gg.request("PUT", DEVICES + "/device", json=read_out(device_id=900241) | {"id": 0}).status_code == 400


def test_deleting_an_unknown_id_is_refused(dev_gg):
    assert dev_gg.request("POST", DEVICES + "/device/delete", json={"id": 999999}).status_code == 404


def test_deleted_detector_is_gone(dev_gg, put):
    put(fresh=True, device=read_out(device_id=DEVICE + 3))
    assert dev_gg.request("POST", DEVICES + "/device/delete", json={"id": DEVICE + 3}).status_code == 200
    assert dev_gg.device(DEVICE + 3) is None


# -- order ----------------------------------------------------------------------------------------------------


def test_made_up_detectors_can_be_reordered_among_themselves(dev_gg, put):
    """The order of the real detectors stays as it is: only the made-up ones change places."""
    ids = [DEVICE + 10, DEVICE + 11, DEVICE + 12]
    for device_id in ids:
        put(fresh=True, device=read_out(device_id=device_id))
    real = [d["id"] for d in dev_gg.devices() if d["id"] not in ids]
    r = dev_gg.request("POST", DEVICES + "/reorder", json={"order": real + list(reversed(ids))})
    assert r.status_code == 200, r.text
    order = [d["id"] for d in dev_gg.devices()]
    assert [i for i in order if i in ids] == list(reversed(ids))
    assert [i for i in order if i not in ids] == real
    for device_id in ids:
        dev_gg.delete_device(device_id)
        time.sleep(0.5)


def test_reorder_with_another_set_of_ids_is_refused(dev_gg):
    order = [d["id"] for d in dev_gg.devices()]
    before = list(order)
    assert dev_gg.request("POST", DEVICES + "/reorder", json={"order": order[:-1] + [999999]}).status_code == 400
    assert [d["id"] for d in dev_gg.devices()] == before


# -- Home Assistant ----------------------------------------------------------------------------------------


def ha_state(ha, obj, device_id=DEVICE, timeout=30):
    unique_id = "%s_%s" % (haid.detector(device_id), obj)
    end = time.time() + timeout
    while True:
        entity = ha.entity_by_unique_id(unique_id)
        if entity or time.time() >= end:
            break
        time.sleep(1)
    assert entity, "Home Assistant has %s" % unique_id
    return entity["entity_id"]


@pytest.mark.ha
def test_readout_values_reach_home_assistant(ha, put):
    put(fresh=True, device=read_out(deinstallationCount=7, alarmCountTotal=12))
    assert ha.wait_state(ha_state(ha, "deinstallation_count"), "7", timeout=30) == "7"
    assert ha.wait_state(ha_state(ha, "alarm_count_total"), "12", timeout=30) == "12"
    assert ha.wait_state(ha_state(ha, "last_readout"), "2026-05-04T10:00:00+00:00", timeout=30) == \
        "2026-05-04T10:00:00+00:00"


@pytest.mark.ha
def test_detector_without_readout_has_unknown_diagnostics(ha, dev_gg, put):
    """Nothing was read out: battery, device state and last readout are unknown, not OK."""
    put(testdata.detector(DEVICE + 4, LOCATION, radio_model=RM_FM_BASIS_X))
    for obj in ("battery_low", "device_fault", "last_readout"):
        assert ha.wait_state(ha_state(ha, obj, DEVICE + 4), "unavailable", timeout=30) == "unavailable", obj
    dev_gg.delete_device(DEVICE + 4)


@pytest.mark.ha
def test_alarming_detector_is_shown_alarming(ha, dev_gg, put):
    """A detector that is added while it is alarming shows the alarm at once."""
    device = read_out(device_id=DEVICE + 5)
    device["isAlarming"] = True
    put(device)
    assert ha.wait_state(ha_state(ha, "smoke", DEVICE + 5), "on", timeout=30) == "on"
    dev_gg.delete_device(DEVICE + 5)
