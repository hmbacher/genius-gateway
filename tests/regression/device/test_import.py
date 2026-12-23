"""The chunked import of the device list (REST): it replaces the list, takes over status, log and alarm count,
one session at a time, abort, expiry after 60 s, the device limit, the device-import event.

An import replaces the whole list. It only runs while Dev-GG has made-up smoke detectors only (Hans
2026-11-29: list-replacing operations may be tested) - a real detector would be deleted. The list it found is
put back at the end.
"""
import time

import pytest

from bench import haid, testdata
from bench.events import EventStream

pytestmark = [pytest.mark.device, pytest.mark.slow]

IMPORT = "/rest/gateway-devices/import/"
IDS = (900231, 900232, 900233)
LOCATIONS = {i: "Regression Import %d" % i for i in IDS}
LIMIT = 50


@pytest.fixture(scope="module")
def found(dev_gg, ha_or_none):
    devices = dev_gg.devices()
    if any(not testdata.is_made_up(d) for d in devices):
        pytest.skip("Dev-GG has real smoke detectors - an import would replace them")
    yield devices
    replace(dev_gg, [d for d in devices])
    if ha_or_none is not None:
        time.sleep(5)
        for area_id, name in ha_or_none.areas_by_id().items():
            if area_id not in ha_or_none.found["areas"] and name in LOCATIONS.values():
                ha_or_none.delete_area(area_id)


def begin(dev_gg):
    r = dev_gg.request("POST", IMPORT + "begin")
    assert r.status_code == 200, r.status_code
    return r.json()["sessionId"]


def post(dev_gg, what, body):
    return dev_gg.request("POST", IMPORT + what, json=body, timeout=30)


def replace(dev_gg, devices, chunk=2):
    session = begin(dev_gg)
    for i in range(0, len(devices), chunk):
        assert post(dev_gg, "chunk", {"sessionId": session, "devices": devices[i:i + chunk]}).status_code == 200
    assert post(dev_gg, "commit", {"sessionId": session}).status_code == 200
    time.sleep(3)


def made_up(device_id):
    return testdata.detector(device_id, LOCATIONS.get(device_id, "Regression Import"))


def test_import_replaces_the_list(dev_gg, found):
    with EventStream(dev_gg, "device-import") as events:
        time.sleep(1)
        t = time.time()
        replace(dev_gg, [made_up(i) for i in IDS])
        saved = events.wait("device-import", lambda d: d.get("state") == "saved", since=t, timeout=20)
        done = events.wait("device-import", lambda d: d.get("state") == "done", since=t, timeout=30)
    devices = dev_gg.devices()
    assert [d["id"] for d in devices] == list(IDS), "in the order of the import"
    assert [d["location"] for d in devices] == [LOCATIONS[i] for i in IDS]
    assert saved is not None and isinstance(saved.data["ha"], bool)
    assert done is not None and done.data["ha"] in ("disabled", "offline", "sent", "renaming")


def test_import_takes_over_status_log_and_alarm_count(dev_gg, found):
    device = dict(made_up(IDS[0]), alarmCount=7,
                  status=[{"flag": 0x04, "active": True, "since": "2026-05-01T08:00:00.000Z"}],
                  events=[{"time": "2026-05-01T08:00:00.000Z", "type": 2, "set": 0x04, "cleared": 0}])
    replace(dev_gg, [device])
    got = dev_gg.device(IDS[0])
    assert got["alarmCount"] == 7
    assert {s["flag"]: s["active"] for s in got["status"]} == {0x04: True}
    assert [(e["type"], e.get("set")) for e in got["events"]] == [(2, 0x04)], "the log of the file, nothing added"
    assert [d["id"] for d in dev_gg.devices()] == [IDS[0]], "the others are gone"


def test_only_one_session_at_a_time(dev_gg, found):
    session = begin(dev_gg)
    try:
        assert dev_gg.request("POST", IMPORT + "begin").status_code == 409
    finally:
        assert post(dev_gg, "abort", {"sessionId": session}).status_code == 200
    post(dev_gg, "abort", {"sessionId": begin(dev_gg)})  # a new one can begin after the abort


def test_abort_discards_the_session(dev_gg, found):
    before = dev_gg.devices()
    session = begin(dev_gg)
    assert post(dev_gg, "chunk", {"sessionId": session, "devices": [made_up(IDS[1])]}).status_code == 200
    assert post(dev_gg, "abort", {"sessionId": session}).status_code == 200
    assert dev_gg.devices() == before
    assert post(dev_gg, "chunk", {"sessionId": session, "devices": [made_up(IDS[2])]}).status_code == 410
    assert post(dev_gg, "commit", {"sessionId": session}).status_code == 410
    assert post(dev_gg, "abort", {"sessionId": session}).status_code == 410


def test_bad_chunk_is_refused_but_keeps_the_entries_before(dev_gg, found):
    session = begin(dev_gg)
    try:
        assert post(dev_gg, "chunk", {"devices": [made_up(IDS[0])]}).status_code == 400, "no session"
        assert post(dev_gg, "chunk", {"sessionId": session}).status_code == 400, "no devices"
        bad = dict(made_up(IDS[2]), id=0)
        assert post(dev_gg, "chunk", {"sessionId": session, "devices": [made_up(IDS[1]), bad]}).status_code == 400
    except AssertionError:
        post(dev_gg, "abort", {"sessionId": session})
        raise
    assert post(dev_gg, "commit", {"sessionId": session}).status_code == 200
    time.sleep(3)
    assert [d["id"] for d in dev_gg.devices()] == [IDS[1]], "the entry before the bad one stayed (documented)"


def test_device_limit(dev_gg, found):
    session = begin(dev_gg)
    try:
        many = [made_up(900200 + i) for i in range(LIMIT)]
        assert post(dev_gg, "chunk", {"sessionId": session, "devices": many}).status_code == 200
        assert post(dev_gg, "chunk", {"sessionId": session, "devices": [made_up(900200 + LIMIT)]}).status_code == 409
    finally:
        post(dev_gg, "abort", {"sessionId": session})


def test_duplicate_ids_are_refused(dev_gg, found):
    """Up to v1.6.2 two devices with one id were imported - the second could neither be edited nor deleted."""
    session = begin(dev_gg)
    try:
        twice = [made_up(IDS[0]), dict(made_up(IDS[0]), location="Regression dup")]
        assert post(dev_gg, "chunk", {"sessionId": session, "devices": twice}).status_code == 400, "in one chunk"
        assert post(dev_gg, "chunk", {"sessionId": session, "devices": [made_up(IDS[0])]}).status_code == 400, \
            "in another chunk (the first entry of the refused chunk stayed)"
    finally:
        post(dev_gg, "abort", {"sessionId": session})


def test_session_expires_after_a_minute(dev_gg, found):
    session = begin(dev_gg)
    time.sleep(65)
    assert post(dev_gg, "chunk", {"sessionId": session, "devices": [made_up(IDS[0])]}).status_code == 410
    post(dev_gg, "abort", {"sessionId": begin(dev_gg)}), "a new session can begin"


@pytest.mark.ha
def test_import_reaches_home_assistant_and_an_empty_one_clears_it(dev_gg, ha, found):
    replace(dev_gg, [made_up(i) for i in IDS])
    time.sleep(8)
    for i in IDS:
        assert ha.entity_by_unique_id(haid.detector(i) + "_smoke") is not None, i
    replace(dev_gg, [])
    time.sleep(8)
    assert dev_gg.devices() == []
    for i in IDS:
        assert ha.entity_by_unique_id(haid.detector(i) + "_smoke") is None, "removed from Home Assistant"
