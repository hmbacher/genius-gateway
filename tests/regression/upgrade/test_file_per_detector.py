"""The device list on flash: a file per smoke detector.

Up to v1.6.2 the device list was one file, written as a whole for every change. Now every smoke detector has
a file of its own in /config/gateway-devices, next to an index with the order; the single file stays as it
was when the list was split, for an older firmware. What is on flash is read over the serial port, and files
are damaged, removed and planted there - then the flash saved before is written back.

The file system holds passwords: only the device list files are looked at, nothing else leaves the fixture.
"""
import json
import os
import time
import zlib

import pytest

from bench import testdata
from bench.flash import FileSystemImage, SerialFlash, filesystem_partition
from bench.run import BACKUP_DIR, RUN_INFO
from bench.upgrade import UpgradeRun

pytestmark = pytest.mark.upgrade

A, B, C, D, E = 900231, 900232, 900233, 900234, 900235
SINGLE = "/config/gateway-devices.json"
DIRECTORY = "/config/gateway-devices"
INDEX = DIRECTORY + "/_index.json"
HA_SETTINGS = "/rest/haSettings"
GARBAGE = b'{"version":3,"devices":[{"id":9002'
UNREADABLE, ACKNOWLEDGE = "/rest/gateway-devices/unreadable", "/rest/gateway-devices/unreadable/acknowledge"


def name(letter):
    return "Regression File %s" % letter


def file_of(device_id):
    return "%s/%d.json" % (DIRECTORY, device_id)


def listing(image):
    """What the file system holds of the device list: {path: bytes}."""
    return {path: image.read(path) for path in image.files("/config")
            if path == SINGLE or path.startswith(DIRECTORY + "/")}


def ids(dev_gg):
    return [d["id"] for d in dev_gg.devices()]


@pytest.fixture(scope="module")
def store(dev_gg, broker, bench_env, serial_log):
    """Everything the tests look at, collected in one go; Dev-GG is put back - flash and all."""
    port = bench_env.first("DEV_GG_SERIAL_PORT", "GG_SERIAL_PORT")
    if not port:
        pytest.skip("the files are read over the serial port of Dev-GG (DEV_GG_SERIAL_PORT)")
    # Made-up smoke detectors come and go here, some with the flash and not through the gateway: Home
    # Assistant must not get to see them. The integration is off for the run and in the saved flash.
    found_ha = dev_gg.get(HA_SETTINGS)
    if found_ha.get("enabled"):
        dev_gg.post(HA_SETTINGS, dict(found_ha, enabled=False))
        time.sleep(8)

    run = UpgradeRun(dev_gg, broker, SerialFlash(port), bench_env["DEV_GG_MAC"], BACKUP_DIR)
    seen = {}
    scratch = os.path.join(BACKUP_DIR, "file-per-detector-fs.bin")
    pause = serial_log.paused("file per detector - esptool needs the port")
    pause.__enter__()

    def settled():
        run.wait_for_firmware(None)
        time.sleep(8)

    def look():
        """The device list files on flash now (reading restarts the device)."""
        run.serial.read(partition.offset, partition.size, scratch)
        with open(scratch, "rb") as f:
            image = FileSystemImage(f.read())
        os.remove(scratch)
        settled()
        return image

    def plant(image):
        with open(scratch, "wb") as f:
            f.write(image.data())
        run.serial.write(partition.offset, scratch)
        os.remove(scratch)
        settled()

    try:
        run.save_device()
        partition = filesystem_partition(run.partitions)
        settled()
        version = dev_gg.get("/rest/gateway-devices")["version"]
        seen["found"] = ids(dev_gg)

        # 1. three smoke detectors are added
        for device_id, letter in ((A, "A"), (B, "B"), (C, "C")):
            dev_gg.put_device(testdata.detector(device_id, name(letter)))
        time.sleep(3)
        image = look()
        seen["added"] = listing(image)

        # 2. one of them is changed
        dev_gg.put_device(dict(dev_gg.device(B), location=name("B changed")))
        time.sleep(3)
        seen["changed"] = listing(look())

        # 3. one of them is deleted
        dev_gg.delete_device(C)
        time.sleep(3)
        image = look()
        seen["deleted"] = listing(image)

        # 4. the file of one of them is damaged
        image.write(file_of(A), b'{"meta":{"version":3},"item":{"id":9002')
        plant(image)
        seen["damaged: devices"] = ids(dev_gg)
        seen["damaged: reported"] = dev_gg.get(UNREADABLE)["devices"]
        dev_gg.restart()
        time.sleep(5)
        seen["damaged: reported after a restart"] = dev_gg.get(UNREADABLE)["devices"]
        seen["damaged: other detector"] = dev_gg.device(B)
        seen["acknowledge"] = dev_gg.request("POST", ACKNOWLEDGE).status_code
        time.sleep(3)
        seen["acknowledged: reported"] = dev_gg.get(UNREADABLE)["devices"]
        image = look()
        seen["acknowledged"] = listing(image)
        seen["acknowledged: reported after the restart"] = dev_gg.get(UNREADABLE)["devices"]

        # 5. an older firmware has changed the single file: it knows detector D only
        older = json.dumps({"version": version, "devices": [testdata.detector(D, name("D"))]}).encode()
        image.write(SINGLE, older)
        plant(image)
        seen["older firmware: planted"] = older
        seen["older firmware: devices"] = ids(dev_gg)
        image = look()
        seen["older firmware"] = listing(image)

        # 6. the index is lost (and there is no single file to fall back to)
        image.delete(INDEX)
        image.delete(SINGLE)
        plant(image)
        seen["index lost: devices"] = dev_gg.devices()
        seen["index lost: reported"] = dev_gg.get(UNREADABLE)["devices"]
        image = look()
        seen["index lost"] = listing(image)

        # 7. a list that was never split: the single file of an older firmware with two detectors
        for path in list(listing(image)):
            image.delete(path)
        image.delete(DIRECTORY)
        unsplit = json.dumps({"version": version, "devices": [testdata.detector(E, name("E")),
                                                              testdata.detector(D, name("D"))]}).encode()
        image.write(SINGLE, unsplit)
        plant(image)
        seen["unsplit: planted"] = unsplit
        seen["unsplit: devices"] = ids(dev_gg)
        image = look()
        seen["unsplit"] = listing(image)

        # 8. the single file is changed into something that is no list
        image.write(SINGLE, GARBAGE)
        plant(image)
        seen["garbage: devices"] = ids(dev_gg)
        seen["garbage"] = listing(look())
    finally:
        try:
            run.restore()
        except Exception as e:  # noqa: BLE001 - the run must end with a clear message, whatever went wrong
            RUN_INFO["RESTORE FAILED"] = ("%s: %s - write %s back to Dev-GG by hand (esptool write-flash 0x0)"
                                                % (type(e).__name__, e, run.backup_path))
            raise
        finally:
            if os.path.exists(scratch):
                os.remove(scratch)
            pause.__exit__(None, None, None)
    if found_ha.get("enabled"):
        dev_gg.post(HA_SETTINGS, found_ha)
        time.sleep(5)
    seen["back"] = ids(dev_gg)
    RUN_INFO["file per detector"] = "; ".join(run.log)
    return seen


def index_of(files):
    return json.loads(files[INDEX])


def item(files, device_id):
    return json.loads(files[file_of(device_id)])["item"]


def test_every_smoke_detector_has_its_file(store):
    files = store["added"]
    for device_id, letter in ((A, "A"), (B, "B"), (C, "C")):
        assert file_of(device_id) in files
        assert item(files, device_id)["id"] == device_id
        assert item(files, device_id)["location"] == name(letter)
    index = index_of(files)
    assert index["order"] == [str(i) for i in store["found"] + [A, B, C]], "the index holds the order"
    assert index["labels"][str(A)] == "%s (smoke detector %d)" % (name("A"), A + 80000000)
    assert "unreadable" not in index
    expected = {INDEX} | {file_of(i) for i in store["found"] + [A, B, C]}
    assert set(files) - {SINGLE} == expected, "nothing else in the directory"


def test_file_of_a_detector_is_a_few_kilobytes(store):
    assert all(len(data) < 8192 for path, data in store["added"].items() if path != SINGLE)


def test_change_of_one_detector_changes_its_file_only(store):
    before, after = store["added"], store["changed"]
    assert item(after, B)["location"] == name("B changed")
    assert after[file_of(A)] == before[file_of(A)] and after[file_of(C)] == before[file_of(C)]
    assert index_of(after)["order"] == index_of(before)["order"]


def test_deleted_detector_loses_its_file(store):
    files = store["deleted"]
    assert file_of(C) not in files
    assert index_of(files)["order"] == [str(i) for i in store["found"] + [A, B]]
    assert file_of(A) in files and file_of(B) in files


def test_single_file_is_left_as_it_was(store):
    """For an older firmware: the list of the day it was split. The index knows the file by size and checksum."""
    single = store["added"].get(SINGLE)
    assert store["changed"].get(SINGLE) == single and store["deleted"].get(SINGLE) == single
    index = index_of(store["deleted"])
    if single is None:
        assert "single" not in index
    else:
        assert index["single"] == {"size": len(single), "crc": zlib.crc32(single) & 0xFFFFFFFF}


def test_damaged_file_costs_one_detector_not_the_list(store):
    assert A not in store["damaged: devices"], "the detector with the damaged file is gone"
    assert B in store["damaged: devices"], "the other one is there"
    assert store["damaged: other detector"]["location"] == name("B changed")


def test_lost_detector_is_reported_until_it_is_acknowledged(store):
    lost = [{"id": A, "label": "%s (smoke detector %d)" % (name("A"), A + 80000000)}]
    assert store["damaged: reported"] == lost
    assert store["damaged: reported after a restart"] == lost, "a restart does not make it go away"
    assert store["acknowledge"] == 200
    assert store["acknowledged: reported"] == []
    assert store["acknowledged: reported after the restart"] == []


def test_acknowledged_loss_is_cleaned_up(store):
    files = store["acknowledged"]
    assert file_of(A) not in files, "what was left of the file is removed"
    index = index_of(files)
    assert "unreadable" not in index
    assert index["order"] == [str(i) for i in store["found"] + [B]]


def test_single_file_changed_by_an_older_firmware_is_taken_over(store):
    """After a downgrade and what was changed with it: the older firmware's list counts."""
    assert store["older firmware: devices"] == [D]
    files = store["older firmware"]
    assert set(files) == {SINGLE, INDEX, file_of(D)}, "the files of the detectors it did not know are removed"
    planted = store["older firmware: planted"]
    assert files[SINGLE] == planted, "and its file is left alone again"
    assert index_of(files)["single"] == {"size": len(planted), "crc": zlib.crc32(planted) & 0xFFFFFFFF}


def test_lost_index_is_rebuilt_from_the_files(store):
    devices = store["index lost: devices"]
    assert [d["id"] for d in devices] == [D]
    assert devices[0]["location"] == name("D")
    assert store["index lost: reported"] == []
    files = store["index lost"]
    assert SINGLE not in files, "no single file is written any more"
    assert index_of(files)["order"] == [str(D)]


def test_list_of_an_older_firmware_is_split_at_the_first_start(store):
    assert store["unsplit: devices"] == [E, D], "in the order of the single file"
    files = store["unsplit"]
    assert set(files) == {SINGLE, INDEX, file_of(E), file_of(D)}
    assert files[SINGLE] == store["unsplit: planted"], "the single file stays for the older firmware"
    assert item(files, E)["location"] == name("E")


def test_single_file_that_is_no_list_is_not_taken_over(store):
    """Whatever damaged it: the files of the smoke detectors are the better source."""
    assert store["garbage: devices"] == [E, D]
    files = store["garbage"]
    assert set(files) == {SINGLE, INDEX, file_of(E), file_of(D)}
    assert index_of(files)["single"] == {"size": len(GARBAGE), "crc": zlib.crc32(GARBAGE) & 0xFFFFFFFF}, \
        "noted as it is now: not looked at again with every start"


def test_flash_written_back_brings_everything_back(store):
    assert store["back"] == store["found"], "Dev-GG is as found"
