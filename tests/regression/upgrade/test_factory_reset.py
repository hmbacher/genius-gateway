"""Factory reset: the configuration is wiped, the gateway starts with the factory defaults - without a WiFi
network it leaves the network and waits on its own access point. What it wrote is read from its flash over
the serial port; then the flash saved before is written back.

The file system holds passwords: only counts, names and comparisons leave the fixture, never a value.
"""
import json
import os
import re
import time

import pytest
import requests

from bench import testdata
from bench.cleanup import remove_test_data
from bench.env import REPO_ROOT
from bench.flash import FileSystemImage, SerialFlash, filesystem_partition
from bench.run import BACKUP_DIR, RUN_INFO
from bench.snapshot import differences, gateway_configuration
from bench.upgrade import UpgradeRun

pytestmark = pytest.mark.upgrade

DEVICE, LOCATION = 900222, "Regression Factory Reset"
DEVICES_INDEX = "/config/gateway-devices/_index.json"
RESET = "/rest/factoryReset"
REFUSED = (401, 403)


def factory(key):
    ini = open(os.path.join(REPO_ROOT, "factory_settings.ini"), encoding="utf-8").read()
    return re.search(key + r'=\\?"?([^"\\\s;]*)', ini).group(1)


def summary(image):
    """What a file system holds, as far as it may be told."""
    files = image.files("/")

    def load(name):
        return json.loads(image.read("/config/" + name)) if "/config/" + name in files else None

    wifi, mqtt, security, ha = (load(n) for n in ("wifiSettings.json", "mqttSettings.json", "securitySettings.json",
                                                   "haSettings.json"))
    # the device list is a file per smoke detector, with an index that holds their order
    index, lines = load("gateway-devices/_index.json"), load("alarm-lines.json")
    detector_files = [name for name in files if name.startswith("/config/gateway-devices/") and name != DEVICES_INDEX]
    return {
        "files": sorted(name for name in files if name not in detector_files),
        "detector files": len(detector_files),
        "wifi networks": len(wifi["wifi_networks"]) if wifi else None,
        "mqtt enabled": mqtt["enabled"] if mqtt else None,
        "mqtt uri is the factory one": mqtt["uri"] == factory("FACTORY_MQTT_URI") if mqtt else None,
        "users": sorted(u["username"] for u in security["users"]) if security else None,
        "jwt secret": security["jwt_secret"] if security else None,  # compared in the fixture, then dropped
        "ha enabled": ha["enabled"] if ha else None,
        "devices": len(index["order"]) if index else None,
        "lines": len(lines["lines"]) if lines else None,
    }


def answers(gateway, timeout=4):
    try:
        return gateway.request("GET", "/rest/features", timeout=timeout).status_code == 200
    except requests.RequestException:
        return False


@pytest.fixture(scope="module")
def reset(dev_gg, guest_gg, anonymous_gg, broker, bench_env, serial_log, ha_or_none):
    """Dev-GG reset to its factory defaults, looked at over the serial port, and put back - flash and all."""
    port = bench_env.first("DEV_GG_SERIAL_PORT", "GG_SERIAL_PORT")
    if not port:
        pytest.skip("the factory reset is undone over the serial port of Dev-GG (DEV_GG_SERIAL_PORT)")
    as_found = gateway_configuration(dev_gg)
    try:
        seen = reset_and_put_back(dev_gg, guest_gg, anonymous_gg, broker, bench_env, serial_log, port)
    finally:
        # wherever it stopped: the made-up smoke detector and alarm line do not stay on Dev-GG
        remove_test_data(dev_gg, ha_or_none, [LOCATION])
    time.sleep(3)
    seen["differences"] = differences(as_found, gateway_configuration(dev_gg))
    yield seen


def reset_and_put_back(dev_gg, guest_gg, anonymous_gg, broker, bench_env, serial_log, port):
    """What was seen on the way; the made-up smoke detector and alarm line are on Dev-GG again at the end."""
    dev_gg.put_device(testdata.detector(DEVICE, LOCATION))
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Regression factory reset")])
    time.sleep(5)  # written to the file system

    run = UpgradeRun(dev_gg, broker, SerialFlash(port), bench_env["DEV_GG_MAC"], BACKUP_DIR)
    seen = {"refused": [guest_gg.request("POST", RESET).status_code, anonymous_gg.request("POST", RESET).status_code]}
    time.sleep(3)
    seen["still there after the refusals"] = answers(dev_gg) and len(dev_gg.devices()) >= 1
    pause = serial_log.paused("factory reset - esptool needs the port")
    pause.__enter__()
    try:
        run.save_device()
        partition = filesystem_partition(run.partitions)
        before = summary(FileSystemImage(run.flash[partition.offset:partition.offset + partition.size]))
        run.wait_for_firmware(None)  # reading the flash restarted the device
        time.sleep(10)
        seen["answer"] = dev_gg.request("POST", RESET, timeout=20).status_code
        left_at = time.time()
        end = left_at + 60
        while answers(dev_gg) and time.time() < end:
            time.sleep(1)
        seen["left the network"] = not answers(dev_gg)
        time.sleep(30)  # it starts with its defaults and writes them
        seen["stays away"] = not answers(dev_gg)

        path = os.path.join(BACKUP_DIR, "factory-reset-fs.bin")
        run.serial.read(partition.offset, partition.size, path)
        with open(path, "rb") as f:
            after = summary(FileSystemImage(f.read()))
        os.remove(path)  # it holds the factory passwords
        seen["secret changed"] = before["jwt secret"] != after["jwt secret"] and bool(after["jwt secret"])
        del before["jwt secret"], after["jwt secret"]
        seen["before"], seen["after"] = before, after
    finally:
        try:
            run.restore()
        except Exception as e:  # noqa: BLE001 - the run must end with a clear message, whatever went wrong
            RUN_INFO["RESTORE FAILED"] = ("%s: %s - write %s back to Dev-GG by hand (esptool write-flash 0x0)"
                                                % (type(e).__name__, e, run.backup_path))
            raise
        finally:
            pause.__exit__(None, None, None)
    guest_gg.sign_in()
    seen["made-up data back"] = any(d["id"] == DEVICE for d in dev_gg.devices())
    RUN_INFO["factory reset"] = "; ".join(run.log)
    return seen


def test_only_an_administrator_resets(reset):
    assert all(code in REFUSED for code in reset["refused"])
    assert reset["still there after the refusals"]


def test_reset_is_accepted_and_the_gateway_leaves_the_network(reset):
    """The factory defaults name no WiFi network: the gateway is on its own access point afterwards."""
    assert reset["answer"] == 200
    assert reset["left the network"] and reset["stays away"]


def test_there_was_something_to_wipe(reset):
    before = reset["before"]
    assert before["devices"] >= 1 and before["lines"] >= 1
    assert before["detector files"] == before["devices"]
    assert before["wifi networks"] >= 1 and before["mqtt uri is the factory one"] is False


def test_configuration_is_wiped(reset):
    after = reset["after"]
    assert after["devices"] == 0 and after["lines"] == 0, "smoke detectors and alarm lines are gone"
    assert after["detector files"] == 0, "and so are the files of the smoke detectors"
    assert after["wifi networks"] == 0, "no WiFi network is known any more"
    assert after["mqtt uri is the factory one"] is True
    assert after["mqtt enabled"] is (factory("FACTORY_MQTT_ENABLED") == "true")
    assert after["ha enabled"] is (factory("FACTORY_HA_ENABLED") == "true")
    assert after["users"] == sorted([factory("FACTORY_ADMIN_USERNAME"), factory("FACTORY_GUEST_USERNAME")])
    assert reset["secret changed"], "the JWT secret is the factory one again"


def test_defaults_are_written_as_files_again(reset):
    """Every settings file the gateway had is there again - with defaults."""
    missing = [name for name in reset["before"]["files"] if name not in reset["after"]["files"]]
    # the scheme of the gateway entity IDs is only noted once Home Assistant was served; the device list
    # as one file is only there for an older firmware, where the list was split from it - not written anew.
    # The log files are no settings: they are gone, and the log starts anew if it is kept in a file
    assert [name for name in missing if name not in ("/config/ha-identity.json", "/config/gateway-devices.json")
            and not name.startswith("/log/")] == []


def test_flash_written_back_brings_everything_back(reset, dev_gg):
    assert reset["made-up data back"], "the device runs the saved flash again"
    assert reset["differences"] == [], "Dev-GG is as found"
    assert dev_gg.request("GET", "/rest/verifyAuthorization").status_code == 200
