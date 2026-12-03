"""What is on flash after the list of smoke detectors changed.

Every smoke detector has a file of its own, and a change writes only the files it touches. The other tests ask
the gateway right after a change - that is the list in memory. Here every way the list can change is followed by
a restart: the list the gateway reads from its files has to be the list it had, down to the last field, in the
same order, and no detector may be reported as lost. Import, single edits, the order, deletions, the list at its
limit, and all of it in a row.

The restart is asked for right after the last change, without a pause: a change over REST is on flash when its
request is answered.

An import replaces the whole list: the module only runs while Dev-GG has made-up smoke detectors only, and the
list it found is put back. Home Assistant does not get to see the detectors - the integration is off for the run.
"""
import json
import os
import time

import pytest

from bench import testdata
from bench.flash import PARTITION_TABLE_OFFSET, PARTITION_TABLE_SIZE, FileSystemImage, SerialFlash, \
    filesystem_partition, parse_partition_table
from bench.run import BACKUP_DIR
from bench.testdata import RM_FM_BASIS, RM_FM_BASIS_X, RM_FM_PRO, RM_FM_PRO_X, TEST_LINE

pytestmark = [pytest.mark.device, pytest.mark.slow]

DEVICES = "/rest/gateway-devices"
UNREADABLE = DEVICES + "/unreadable"
HA_SETTINGS = "/rest/haSettings"
DIRECTORY = "/config/gateway-devices"
INDEX = DIRECTORY + "/_index.json"
LIMIT = 50

R1, R2, R3, R4, R5, R6, N7, N8 = range(900272, 900280)
LINE_A, LINE_B = TEST_LINE + 0x14, TEST_LINE + 0x15


def base():
    """Six smoke detectors that differ in everything a detector can differ in."""
    return [
        dict(testdata.read_out_detector(R1, "Regression Persist 1", RM_FM_PRO_X, LINE_A, "A", 3), alarmCount=7,
             status=[{"flag": 0x04, "active": True, "since": "2026-05-01T08:00:00.000Z"}],
             events=[{"time": "2026-05-01T08:00:00.000Z", "type": 2, "set": 0x04, "cleared": 0}]),
        testdata.read_out_detector(R2, "Regression Persist 2", RM_FM_BASIS, LINE_A, "B", 2, manual=True),
        testdata.detector(R3, 'Regression Küche "Süd" \\ 1. OG <b>', line_id=LINE_B),
        testdata.detector(R4, "Regression Persist 4", radio_model=RM_FM_BASIS_X, line_id=LINE_B),
        testdata.detector(R5, "Regression Persist 5", radio_model=RM_FM_PRO, line_id=0),
        testdata.read_out_detector(R6, "Regression Persist 6", RM_FM_PRO_X, LINE_B, "H", 7),
    ]


@pytest.fixture(scope="module")
def found(dev_gg):
    devices = dev_gg.devices()
    if any(not testdata.is_made_up(d) for d in devices):
        pytest.skip("Dev-GG has real smoke detectors - an import would replace them")
    ha = dev_gg.get(HA_SETTINGS)
    if ha.get("enabled"):
        dev_gg.post(HA_SETTINGS, dict(ha, enabled=False))
        time.sleep(8)
    yield devices
    import_list(dev_gg, devices)
    if ha.get("enabled"):
        dev_gg.post(HA_SETTINGS, ha)
        time.sleep(5)


def import_list(dev_gg, devices, chunk=2):
    """The chunked import, as the web interface does it."""
    session = dev_gg.post(DEVICES + "/import/begin")["sessionId"]
    for i in range(0, len(devices), chunk):
        dev_gg.post(DEVICES + "/import/chunk", {"sessionId": session, "devices": devices[i:i + chunk]}, timeout=30)
    dev_gg.post(DEVICES + "/import/commit", {"sessionId": session}, timeout=120)


def ids(devices):
    return [d["id"] for d in devices]


def by_id(dev_gg, device_id):
    return next(d for d in dev_gg.devices() if d["id"] == device_id)


def survives_a_restart(dev_gg):
    """Restart now. The list read from the files is the list the gateway had. Returns it."""
    before = dev_gg.devices()
    dev_gg.restart()
    after = dev_gg.devices()
    assert ids(after) == ids(before), "the same smoke detectors in the same order"
    for was, now in zip(before, after):
        differing = sorted(k for k in set(was) | set(now) if was.get(k) != now.get(k))
        assert not differing, "smoke detector %d came back with other %s: %s -> %s" % (
            was["id"], differing, {k: was.get(k) for k in differing}, {k: now.get(k) for k in differing})
    assert dev_gg.get(UNREADABLE)["devices"] == [], "no smoke detector is reported as lost"
    return after


# -- import ---------------------------------------------------------------------------------------------------


def test_imported_list_is_the_list_after_a_restart(dev_gg, found):
    import_list(dev_gg, base())
    after = survives_a_restart(dev_gg)
    assert ids(after) == [R1, R2, R3, R4, R5, R6]
    assert after[2]["location"] == base()[2]["location"], "a location with umlauts, quotes and a backslash"
    assert after[0]["alarmCount"] == 7 and [e["type"] for e in after[0]["events"]] == [2]
    assert {s["flag"]: s["active"] for s in after[0]["status"]} == {0x04: True}
    assert after[1]["radioModule"]["lineManual"] is True


def test_import_over_a_list_it_overlaps_with(dev_gg, found):
    """Two detectors stay as they are, one comes with other values, three go, two are new - in another order."""
    import_list(dev_gg, base())
    one, _, three, _, five, _ = base()
    changed = dict(three, location="Regression Persist 3 imported again")
    changed["radioModule"] = dict(three["radioModule"], lineId=LINE_A)
    new = [testdata.detector(N7, "Regression Persist 7", line_id=LINE_A),
           testdata.read_out_detector(N8, "Regression Persist 8", RM_FM_PRO, LINE_B, "C", 4, manual=True)]
    import_list(dev_gg, [new[0], changed, one, new[1], five])
    after = survives_a_restart(dev_gg)
    assert ids(after) == [N7, R3, R1, N8, R5]
    assert after[1]["location"] == "Regression Persist 3 imported again"
    assert after[1]["radioModule"]["lineId"] == LINE_A


def test_import_of_a_shorter_list_then_none_then_all_again(dev_gg, found):
    import_list(dev_gg, base())
    import_list(dev_gg, base()[3:4])
    assert ids(survives_a_restart(dev_gg)) == [R4]
    import_list(dev_gg, [])
    assert survives_a_restart(dev_gg) == []
    import_list(dev_gg, base())
    assert ids(survives_a_restart(dev_gg)) == [R1, R2, R3, R4, R5, R6]


def test_two_imports_in_a_row(dev_gg, found):
    """The second one starts as soon as the first is answered."""
    import_list(dev_gg, base())
    import_list(dev_gg, list(reversed(base()[:4])))
    assert ids(survives_a_restart(dev_gg)) == [R4, R3, R2, R1]


# -- single smoke detectors -----------------------------------------------------------------------------------


def test_order(dev_gg, found):
    import_list(dev_gg, base())
    dev_gg.post(DEVICES + "/reorder", {"order": [R6, R5, R4, R3, R2, R1]})
    assert ids(survives_a_restart(dev_gg)) == [R6, R5, R4, R3, R2, R1]
    dev_gg.post(DEVICES + "/reorder", {"order": [R1, R6, R5, R4, R3, R2]})  # the last one to the front
    dev_gg.post(DEVICES + "/reorder", {"order": [R1, R6, R4, R5, R3, R2]})  # and two in the middle swapped
    assert ids(survives_a_restart(dev_gg)) == [R1, R6, R4, R5, R3, R2]


def test_single_attributes(dev_gg, found):
    """One value of one detector at a time, each on another detector."""
    import_list(dev_gg, base())
    dev_gg.put_device(dict(by_id(dev_gg, R1), location='Regression Persist 1 "geändert"'))
    old = by_id(dev_gg, R2)
    dev_gg.put_device(dict(old, radioModule=dict(old["radioModule"], lineCharacter="D", lineNumber=5)))
    moved = by_id(dev_gg, R4)
    dev_gg.put_device(dict(moved, radioModule=dict(moved["radioModule"], lineId=LINE_A)))
    other = by_id(dev_gg, R5)
    dev_gg.put_device(dict(other, radioModule=dict(other["radioModule"], model=RM_FM_PRO_X)))
    after = {d["id"]: d for d in survives_a_restart(dev_gg)}
    assert after[R1]["location"] == 'Regression Persist 1 "geändert"'
    assert (after[R2]["radioModule"]["lineCharacter"], after[R2]["radioModule"]["lineNumber"]) == ("D", 5)
    assert after[R4]["radioModule"]["lineId"] == LINE_A
    assert after[R5]["radioModule"]["model"] == RM_FM_PRO_X
    assert after[R3] == by_id(dev_gg, R3) and after[R6]["location"] == "Regression Persist 6", "the others untouched"


def test_every_detector_edited_in_a_row(dev_gg, found):
    import_list(dev_gg, base())
    for device in dev_gg.devices():
        dev_gg.put_device(dict(device, location="%s edited" % device["location"][:40]))
    after = survives_a_restart(dev_gg)
    assert all(d["location"].endswith(" edited") for d in after) and len(after) == 6


def test_same_detector_edited_several_times(dev_gg, found):
    """The file is written again and again: the last value counts."""
    import_list(dev_gg, base())
    for round_ in range(5):
        dev_gg.put_device(dict(by_id(dev_gg, R3), location="Regression Persist 3 round %d" % round_))
    assert {d["id"]: d for d in survives_a_restart(dev_gg)}[R3]["location"] == "Regression Persist 3 round 4"


def test_first_middle_and_last_are_deleted(dev_gg, found):
    import_list(dev_gg, base())
    for device_id in (R1, R4, R6):
        dev_gg.delete_device(device_id)
    assert ids(survives_a_restart(dev_gg)) == [R2, R3, R5]


def test_deleted_detector_is_added_again(dev_gg, found):
    """The same id, and with it the same file name, with other content - it goes to the end of the list."""
    import_list(dev_gg, base())
    dev_gg.delete_device(R2)
    dev_gg.put_device(testdata.detector(R2, "Regression Persist 2 again", line_id=LINE_B))
    after = survives_a_restart(dev_gg)
    assert ids(after) == [R1, R3, R4, R5, R6, R2]
    assert after[-1]["location"] == "Regression Persist 2 again"
    assert after[-1]["radioModule"]["model"] == RM_FM_PRO_X and not after[-1]["radioModule"].get("lineManual")


def test_added_detectors_one_by_one(dev_gg, found):
    import_list(dev_gg, [])
    for device in base():
        dev_gg.put_device(device)
    assert ids(survives_a_restart(dev_gg)) == [R1, R2, R3, R4, R5, R6]


def test_status_reset(dev_gg, found):
    import_list(dev_gg, base())
    assert any(s["active"] for s in by_id(dev_gg, R1)["status"])
    dev_gg.post(DEVICES + "/device/reset-status", {"id": R1})
    after = {d["id"]: d for d in survives_a_restart(dev_gg)}
    assert not any(s.get("active") for s in after[R1].get("status", [])), "the reset is on flash"


def test_list_sent_as_a_whole(dev_gg, found):
    """The list replaced by one request (the web interface imports in chunks; this is the REST way)."""
    import_list(dev_gg, base())
    listing = dev_gg.get(DEVICES)
    devices = [d for d in listing["devices"] if d["id"] != R5]
    devices[0] = dict(devices[0], location="Regression Persist 1 as a whole")
    devices.reverse()
    dev_gg.post(DEVICES, dict(listing, devices=devices), timeout=60)
    after = survives_a_restart(dev_gg)
    assert ids(after) == [R6, R4, R3, R2, R1]
    assert after[-1]["location"] == "Regression Persist 1 as a whole"


# -- everything in a row -------------------------------------------------------------------------------------


def test_everything_in_a_row(dev_gg, found):
    """Import, edit, order, delete, add, order, import over it, edit - one restart at the end."""
    import_list(dev_gg, base())
    dev_gg.put_device(dict(by_id(dev_gg, R2), location="Regression Persist 2 step 1"))
    dev_gg.post(DEVICES + "/reorder", {"order": [R3, R1, R2, R6, R5, R4]})
    dev_gg.delete_device(R6)
    dev_gg.put_device(testdata.detector(N7, "Regression Persist 7 step 2", line_id=LINE_A))
    dev_gg.post(DEVICES + "/reorder", {"order": [N7, R4, R5, R2, R1, R3]})
    assert ids(dev_gg.devices()) == [N7, R4, R5, R2, R1, R3]

    kept = {d["id"]: d for d in dev_gg.devices()}
    import_list(dev_gg, [kept[R2], dict(kept[R3], location="Regression Persist 3 step 3"), base()[5], kept[N7]])
    dev_gg.put_device(dict(by_id(dev_gg, N7), location="Regression Persist 7 step 4"))
    dev_gg.delete_device(R2)
    dev_gg.put_device(testdata.detector(N8, "Regression Persist 8 step 5", line_id=LINE_B))
    dev_gg.post(DEVICES + "/reorder", {"order": [N8, R6, N7, R3]})

    after = survives_a_restart(dev_gg)
    assert ids(after) == [N8, R6, N7, R3]
    assert [d["location"] for d in after] == ["Regression Persist 8 step 5", "Regression Persist 6",
                                              "Regression Persist 7 step 4", "Regression Persist 3 step 3"]
    # and once more: what the second start wrote (nothing, it should be) is the same list
    assert survives_a_restart(dev_gg) == after


# -- the list at its limit, and what is left in the directory --------------------------------------------------


def many():
    return [testdata.detector(900200 + i, "Regression Persist Many %02d" % i, line_id=LINE_A if i % 2 else LINE_B)
            for i in range(LIMIT)]


def test_list_at_its_limit(dev_gg, found):
    import_list(dev_gg, many())
    after = survives_a_restart(dev_gg)
    assert ids(after) == [900200 + i for i in range(LIMIT)]
    dev_gg.put_device(dict(after[LIMIT // 2], location="Regression Persist Many edited"))
    dev_gg.post(DEVICES + "/reorder", {"order": list(reversed(ids(after)))})
    after = survives_a_restart(dev_gg)
    assert ids(after) == [900200 + i for i in reversed(range(LIMIT))]
    assert after[LIMIT - 1 - LIMIT // 2]["location"] == "Regression Persist Many edited"


def test_restart_right_after_an_import_waits_for_its_write(dev_gg, found, serial_log):
    """An import answers before the list is written - fifty files take seconds. A restart asked for right then
    used to cut the write off: the list had made it to the flash, the files of the detectors that went had not
    been removed (2026-12-01). The restart now waits for the write, or does it itself."""
    if not serial_log.available:
        pytest.skip("what was written before the restart is read from the serial log of Dev-GG")
    import_list(dev_gg, base())
    survives_a_restart(dev_gg)
    since = time.time()
    import_list(dev_gg, many())
    after = survives_a_restart(dev_gg)
    assert ids(after) == [900200 + i for i in range(LIMIT)]
    time.sleep(3)
    log = serial_log.lines_since(since)
    restart = next(i for i, line in enumerate(log) if "Device restart scheduled" in line)
    stopped = next(i for i, line in enumerate(log) if i > restart and "rst:0x" in line)
    assert any("gateway-devices.json written" in line for line in log[:stopped]), "the write got to its end"
    assert not any("no element of the list" in line for line in log), "and left no file behind"


def test_directory_holds_the_list_and_nothing_else(dev_gg, found, bench_env, serial_log):
    """After fifty smoke detectors gave way to three: three files and the index. Read from the flash itself."""
    port = bench_env.first("DEV_GG_SERIAL_PORT", "GG_SERIAL_PORT")
    if not port:
        pytest.skip("the files are read over the serial port of Dev-GG (DEV_GG_SERIAL_PORT)")
    import_list(dev_gg, many())
    three = [many()[40], dict(many()[3], location="Regression Persist Many kept"), base()[2]]
    import_list(dev_gg, three)
    listed = survives_a_restart(dev_gg)

    serial = SerialFlash(port)
    scratch = os.path.join(BACKUP_DIR, "list-persistence-fs.bin")
    os.makedirs(BACKUP_DIR, exist_ok=True)
    try:
        with serial_log.paused("list persistence - esptool needs the port"):
            assert serial.mac() == bench_env["DEV_GG_MAC"].replace(":", "").lower(), "the chip on the port is Dev-GG"
            serial.read(PARTITION_TABLE_OFFSET, PARTITION_TABLE_SIZE, scratch, after="no-reset")
            with open(scratch, "rb") as f:
                partition = filesystem_partition(parse_partition_table(f.read()))
            started = time.time()
            serial.read(partition.offset, partition.size, scratch)
            with open(scratch, "rb") as f:
                image = FileSystemImage(f.read())
    finally:
        if os.path.exists(scratch):
            os.remove(scratch)  # the image holds the settings of Dev-GG: only the device list is looked at
    dev_gg.wait_for_restart(started)

    files = {path: image.read(path) for path in image.files("/config") if path.startswith(DIRECTORY + "/")}
    expected = [900240, 900203, R3]
    assert set(files) == {INDEX} | {"%s/%d.json" % (DIRECTORY, i) for i in expected}, "three files and the index"
    assert json.loads(files[INDEX])["order"] == [str(i) for i in expected]
    for device in listed:
        item = json.loads(files["%s/%d.json" % (DIRECTORY, device["id"])])["item"]
        assert item["location"] == device["location"]
        assert item["radioModule"]["sn"] == device["radioModule"]["sn"]
    assert ids(dev_gg.devices()) == expected
