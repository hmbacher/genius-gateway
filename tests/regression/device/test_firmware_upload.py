"""A firmware upload that must be refused: Dev-GG answers with the error code, names the reason in the
`otastatus` event, keeps running and stays on its firmware.

Only files that fail a check are sent - except the case of a wrong MD5 hash, which sends the firmware Dev-GG
already runs (`--firmware-bin`, checked against the size and version of the running image): it is written
to the other app partition and must be thrown away; should the check fail, Dev-GG would restart into the
same firmware.
"""
import hashlib
import os
import time

import pytest

from bench.events import EventStream

pytestmark = pytest.mark.device

UPLOAD = "/rest/uploadFirmware"
ESP32S3_CHIP_ID = 9


def _upload(gateway, filename, data, timeout=120):
    return gateway.request("POST", UPLOAD, files={"file": (filename, data, "application/octet-stream")},
                           timeout=timeout)


def _image_header(chip_id):
    """The start of an application image: magic byte 0xE9, the chip ID at offset 12."""
    header = bytearray(64)
    header[0] = 0xE9
    header[1] = 1  # one segment
    header[12] = chip_id
    return bytes(header)


@pytest.fixture
def running(dev_gg):
    """Firmware and uptime before the test - and after it, Dev-GG must still run them."""
    before = dev_gg.system_status()
    started = time.time()
    with EventStream(dev_gg, "otastatus", "rssi") as events:
        # the subscriptions are taken in order: once an rssi event is there, otastatus is subscribed too
        assert events.wait("rssi", timeout=5) is not None
        yield events
    after = dev_gg.system_status()
    assert after["firmware_version"] == before["firmware_version"]
    assert after["uptime"] >= before["uptime"] + int(time.time() - started) - 2, "Dev-GG did not restart"


def _error_event(events, since):
    event = events.wait("otastatus", lambda d: d.get("status") == "error", since=since, timeout=5)
    return event.data["error"] if event else None


def test_md5_of_the_wrong_length_is_refused(dev_gg, running):
    r = _upload(dev_gg, "firmware.md5", b"0123456789abcdef")
    assert r.status_code == 422


@pytest.mark.parametrize("filename", ["firmware", "firmware.txt", "firmware.bin.zip"])
def test_file_that_is_no_firmware_or_md5_is_refused(dev_gg, running, filename):
    assert _upload(dev_gg, filename, _image_header(ESP32S3_CHIP_ID) + bytes(64)).status_code == 406


def test_file_that_is_no_application_image_is_refused(dev_gg, running):
    t = time.time()
    r = _upload(dev_gg, "firmware.bin", b"\x00" + os.urandom(4095))  # no magic byte 0xE9
    assert r.status_code == 503
    assert _error_event(running, t) == "Wrong firmware for this device"


def test_image_for_another_chip_is_refused(dev_gg, running):
    t = time.time()
    r = _upload(dev_gg, "firmware.bin", _image_header(0) + bytes(4032))  # chip ID 0: ESP32
    assert r.status_code == 503
    assert _error_event(running, t) == "Wrong firmware for this device"


def test_image_larger_than_the_app_partition_is_refused(dev_gg, running):
    t = time.time()
    partition = dev_gg.system_status()["free_sketch_space"]  # the other app partition
    r = _upload(dev_gg, "firmware.bin", _image_header(ESP32S3_CHIP_ID) + bytes(partition + 64 * 1024))
    assert r.status_code == 413
    assert "too large" in (_error_event(running, t) or "")


@pytest.fixture(scope="module")
def own_firmware(pytestconfig, dev_gg):
    path = pytestconfig.getoption("--firmware-bin")
    if not path:
        pytest.skip("needs --firmware-bin")
    with open(path, "rb") as f:
        image = f.read()
    status = dev_gg.system_status()
    if len(image) != status["sketch_size"] or status["firmware_version"].encode() not in image:
        pytest.skip("--firmware-bin is not the firmware Dev-GG runs")
    return image


def test_image_with_the_wrong_md5_is_thrown_away(dev_gg, running, own_firmware):
    wrong = hashlib.md5(own_firmware + b"x").hexdigest().encode()
    r = _upload(dev_gg, "firmware.md5", wrong)
    assert r.status_code == 200 and r.json()["md5"] == wrong.decode()
    t = time.time()
    r = _upload(dev_gg, "firmware.bin", own_firmware, timeout=300)
    assert r.status_code == 500
    assert "MD5" in (_error_event(running, t) or "")
