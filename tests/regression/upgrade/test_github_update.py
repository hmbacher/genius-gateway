"""Update from GitHub: the gateway downloads a release itself and installs it (POST /rest/downloadUpdate),
as the Firmware Update page starts it.

The firmware under test is asked for a file that is not there, for one that is no firmware, and then for
a release (--github-update-to, the firmware file for the board of Dev-GG). That it really runs the release
afterwards is told by the size of the running firmware. The flash saved before is written back at the end.

A release without adoption (up to v1.7.0) takes every alarm line of the list for one of its own - also the
ones the firmware under test only heard - and would announce them to Home Assistant. Home Assistant is
therefore switched off on Dev-GG for the update; the flash written back has it as it was.
"""
import os
import time

import pytest

from bench.events import EventStream
from bench.flash import SerialFlash
from bench.run import BACKUP_DIR, FIRMWARE_DIR, RUN_INFO
from bench.snapshot import gateway_configuration
from bench.upgrade import RELEASES, UpgradeRun, release_binary

pytestmark = pytest.mark.upgrade

UPDATE = "/rest/downloadUpdate"
HA_SETTINGS = "/rest/haSettings"
EVENT = "otastatus"


def ask(dev_gg, events, url, done, timeout):
    """Ask for an update from `url` and collect the events until one has the status `done`."""
    asked = time.time()
    answer = dev_gg.request("POST", UPDATE, json={"download_url": url}, timeout=30).status_code
    events.wait(EVENT, lambda data: data.get("status") == done, since=asked, timeout=timeout)
    time.sleep(1)
    return {"asked": asked, "answer": answer, "events": [e.data for e in events.since(asked, EVENT)]}


def statuses(case):
    """The statuses of a case in the order they came, without repetitions: ['preparing', 'progress', ...]"""
    order = []
    for data in case["events"]:
        if not order or order[-1] != data["status"]:
            order.append(data["status"])
    return order


@pytest.fixture(scope="module")
def update(dev_gg, broker, bench_env, serial_log, pytestconfig):
    """Dev-GG updated from GitHub by itself, and put back - flash and all."""
    port = bench_env.first("DEV_GG_SERIAL_PORT", "GG_SERIAL_PORT")
    if not port:
        missing = "the update from GitHub is undone over the serial port of Dev-GG (DEV_GG_SERIAL_PORT)"
        if pytestconfig.getoption("--release") or pytestconfig.getoption("--profile") == "release":
            pytest.fail(missing, pytrace=False)
        pytest.skip(missing)
    version = pytestconfig.getoption("--github-update-to")
    before = dev_gg.system_status()
    name = "Genius-Gateway_%s_%s" % (before["build_target"], version.replace(".", "-"))
    release = release_binary(version, before["build_target"], FIRMWARE_DIR)
    if os.path.getsize(release) == before["sketch_size"]:
        pytest.skip("Dev-GG runs a firmware of the size of release %s: the update could not be told from it" % version)

    run = UpgradeRun(dev_gg, broker, SerialFlash(port), bench_env["DEV_GG_MAC"], BACKUP_DIR)
    seen = {"version": version, "release size": os.path.getsize(release), "before": before}
    pause = serial_log.paused("update from GitHub - esptool needs the port")
    pause.__enter__()
    try:
        run.save_device()
        run.wait_for_firmware(None)  # reading the flash restarted the device
        dev_gg.wait_settled(60)
        ha_settings = dev_gg.get(HA_SETTINGS)
        if ha_settings["enabled"]:
            dev_gg.post(HA_SETTINGS, dict(ha_settings, enabled=False))
            time.sleep(5)
        as_found = gateway_configuration(dev_gg)
        with EventStream(dev_gg, EVENT) as events:
            time.sleep(1)
            seen["missing"] = ask(dev_gg, events, "%s/v%s/%s-no-such-file.bin" % (RELEASES, version, name), "error", 90)
            time.sleep(5)
            seen["missing"].update(status=dev_gg.system_status(), since=time.time() - seen["missing"]["asked"])
            seen["no firmware"] = ask(dev_gg, events, "%s/v%s/%s.md5" % (RELEASES, version, name), "error", 90)
            time.sleep(5)
            seen["no firmware"].update(status=dev_gg.system_status(), since=time.time() - seen["no firmware"]["asked"])
            seen["release"] = ask(dev_gg, events, "%s/v%s/%s.bin" % (RELEASES, version, name), "finished", 600)
        try:
            dev_gg.wait_for_restart(seen["release"]["asked"], timeout=660)
            seen["after"] = dev_gg.system_status()
            time.sleep(15)
            now = gateway_configuration(dev_gg)
            # the release lists the lines that were only heard as well: the registered ones are all there
            seen["lines kept"] = all(line in now["lines"] for line in as_found["lines"])
            # the release may know fewer options than the firmware under test: those it knows are unchanged
            seen["settings changed"] = ["%s: %s" % (path, key) for path, values in now["settings"].items()
                                        for key in values
                                        if key in as_found["settings"][path] and values[key] != as_found["settings"][path][key]]
        except TimeoutError:
            seen["after"] = None
    finally:
        try:
            run.restore()
        except Exception as e:  # noqa: BLE001 - the run must end with a clear message, whatever went wrong
            RUN_INFO["RESTORE FAILED"] = ("%s: %s - write %s back to Dev-GG by hand (esptool write-flash 0x0)"
                                                % (type(e).__name__, e, run.backup_path))
            raise
        finally:
            pause.__exit__(None, None, None)
    seen["back"] = dev_gg.system_status()
    RUN_INFO["update from GitHub"] = "; ".join(run.log)
    return seen


@pytest.mark.parametrize("case", ["missing", "no firmware"])
def test_download_that_fails_is_reported(update, case):
    """A file that is not on GitHub, a file that is no firmware: the page is told so."""
    assert update[case]["answer"] == 200
    assert statuses(update[case])[0] == "preparing"
    assert statuses(update[case])[-1] == "error"
    assert update[case]["events"][-1]["error"], "the event says what went wrong"


@pytest.mark.parametrize("case", ["missing", "no firmware"])
def test_download_that_fails_changes_nothing(update, case):
    """The gateway goes on with the firmware it has - no restart, and the next update still works."""
    status = update[case]["status"]
    assert status["sketch_size"] == update["before"]["sketch_size"]
    assert status["uptime"] > update[case]["since"], "it did not restart since it was asked"


def test_update_is_reported_step_by_step(update):
    case = update["release"]
    assert case["answer"] == 200
    assert statuses(case) == ["preparing", "progress", "finished"]
    progress = [data["progress"] for data in case["events"] if data["status"] == "progress"]
    assert progress == sorted(progress) and len(progress) >= 10, "the progress only goes up"
    assert {data["total_bytes"] for data in case["events"] if data["status"] == "progress"} == {update["release size"]}


def test_gateway_runs_the_release_afterwards(update):
    after = update["after"]
    assert after is not None, "the gateway came back after the update"
    assert after["sketch_size"] == update["release size"]
    assert after["firmware_version"] == update["version"]
    assert after["cpu_reset_reason"] == "Software reset via esp_restart"


def test_settings_and_alarm_lines_are_kept(update):
    """The smoke detectors are not compared: an older release reads the list as it was when the firmware
    under test took it over, not what was changed since."""
    assert update["after"] is not None
    assert update["lines kept"]
    assert update["settings changed"] == []


def test_flash_written_back_brings_the_firmware_under_test_back(update):
    assert update["back"]["sketch_size"] == update["before"]["sketch_size"]
    assert update["back"]["firmware_version"] == update["before"]["firmware_version"]
