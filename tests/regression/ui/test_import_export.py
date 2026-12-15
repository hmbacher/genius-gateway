"""Export and import of the smoke detector list in the web interface, files of older formats, delete all.

Import and delete all replace the whole list: the tests only run while Dev-GG has made-up smoke detectors only
(Hans 2026-11-29: list-replacing operations may be tested). The list found is put back at the end.
"""
import json
import time

import pytest

from bench import haid, testdata
from bench.cleanup import remove_test_data
from bench.webui import DIALOG, ROWS

pytestmark = pytest.mark.ui

LIST = "/gateway/smoke-detectors"
A, B, OLD, NEW = 900234, 900235, 900236, 900237
LOCATIONS = {A: "Regression Export A", B: "Regression Export B", OLD: "Regression Old File", NEW: "Regression New File"}
FILE_VERSION = 3
EXPORTED = {}  # the file of the export test, for the import test after it


@pytest.fixture(scope="module")
def found(webui, dev_gg, ha_or_none):
    devices = dev_gg.devices()
    if any(not testdata.is_made_up(d) for d in devices):
        pytest.skip("Dev-GG has real smoke detectors - an import would replace them")
    for device_id in (A, B):
        dev_gg.put_device(testdata.detector(device_id, LOCATIONS[device_id]))
        time.sleep(1)
    yield devices
    webui.close()
    remove_test_data(dev_gg, ha_or_none, list(LOCATIONS.values()))


def open_list(webui, page):
    webui.goto(page, LIST, ROWS + ", p:has-text('No smoke detectors configured yet')")


def load(page, path):
    page.locator("input#upload").set_input_files(str(path))


def finish_import(page, timeout=60000):
    """Wait for the import dialog to report success, return its text, close it."""
    dialog = page.locator(DIALOG, has_text="Importing Devices")
    dialog.wait_for()
    dialog.get_by_role("button", name="Close").wait_for(timeout=timeout)
    text = " ".join(dialog.inner_text().split())
    dialog.get_by_role("button", name="Close").click()
    dialog.wait_for(state="detached")
    page.wait_for_timeout(1000)
    return text


def write(tmp_path_factory, name, content):
    path = tmp_path_factory.mktemp("import") / name
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


def test_export_writes_the_list(webui, admin, dev_gg, found, tmp_path_factory):
    open_list(webui, admin)
    with admin.expect_download() as download:
        admin.locator("button[aria-label='Save smoke detector configuration to file']").click()
    path = tmp_path_factory.mktemp("export") / "export.json"
    download.value.save_as(path)
    exported = json.loads(path.read_text(encoding="utf-8"))
    assert exported["version"] == FILE_VERSION
    assert [(d["id"], d["location"], d["smokeDetector"]["sn"]) for d in exported["devices"]] == \
        [(d["id"], d["location"], d["smokeDetector"]["sn"]) for d in dev_gg.devices()]
    EXPORTED["path"] = path


def test_import_of_the_export_brings_the_list_back(webui, admin, dev_gg, found):
    dev_gg.delete_device(B)
    time.sleep(1)
    open_list(webui, admin)
    load(admin, EXPORTED["path"])
    assert "2 devices imported." in finish_import(admin)
    assert [d["id"] for d in dev_gg.devices()] == [A, B]


def test_file_of_the_first_format_is_migrated(webui, admin, dev_gg, found, tmp_path_factory):
    """Version 0 (no version field): models counted from 0, a production date of the radio module."""
    old = {"devices": [{"id": OLD, "location": LOCATIONS[OLD], "isAlarming": False, "registration": 2,
                        "smokeDetector": {"model": 0, "sn": 80000000 + OLD, "productionDate": "2021-03-01T00:00:00.000Z"},
                        "radioModule": {"model": 0, "sn": 70000000 + OLD, "productionDate": "2021-03-01T00:00:00.000Z"}}]}
    open_list(webui, admin)
    load(admin, write(tmp_path_factory, "v0.json", old))
    text = finish_import(admin)
    assert "older backup (v0)" in text and "(v%d)" % FILE_VERSION in text, "the dialog says it was migrated"
    device = dev_gg.device(OLD)
    assert device["smokeDetector"]["model"] == testdata.SD_GENIUS_PLUS_X
    assert device["radioModule"]["model"] == testdata.RM_FM_BASIS_X
    assert [d["id"] for d in dev_gg.devices()] == [OLD], "the list is the one of the file"


def test_old_module_loses_its_unreliable_line_in_a_version_1_file(webui, admin, dev_gg, found, tmp_path_factory):
    """Version 1 backups stored the line an old FM module reported acoustically - not trustworthy."""
    device = testdata.read_out_detector(OLD, LOCATIONS[OLD], testdata.RM_FM_BASIS, testdata.TEST_LINE, "A", 1)
    manual = testdata.read_out_detector(NEW, LOCATIONS[NEW], testdata.RM_FM_PRO, testdata.TEST_LINE, "B", 2,
                                        manual=True)
    open_list(webui, admin)
    load(admin, write(tmp_path_factory, "v1.json", {"version": 1, "devices": [device, manual]}))
    finish_import(admin)
    old = dev_gg.device(OLD)["radioModule"]
    assert not old.get("lineCharacter") and not old.get("lineId"), "Line not known"
    kept = dev_gg.device(NEW)["radioModule"]
    assert (kept.get("lineCharacter"), kept.get("lineNumber")) == ("B", 2), "a line entered by hand stays"


def test_file_of_a_newer_version_is_refused(webui, admin, dev_gg, found, tmp_path_factory):
    before = dev_gg.devices()
    open_list(webui, admin)
    load(admin, write(tmp_path_factory, "v9.json", {"version": FILE_VERSION + 1, "devices": []}))
    dialog = admin.locator(DIALOG, has_text="Incompatible File Version")
    dialog.wait_for()
    assert "v%d" % (FILE_VERSION + 1) in dialog.inner_text()
    admin.keyboard.press("Escape")
    admin.wait_for_timeout(500)
    assert dev_gg.devices() == before


def test_file_without_a_device_list_is_refused(webui, admin, dev_gg, found, tmp_path_factory):
    before = dev_gg.devices()
    open_list(webui, admin)
    load(admin, write(tmp_path_factory, "bad.json", {"something": "else"}))
    admin.get_by_text("Invalid smoke detectors format.").wait_for(timeout=5000)
    assert dev_gg.devices() == before


def test_alarm_state_in_a_file_can_be_cleared(webui, admin, dev_gg, found, tmp_path_factory):
    alarming = dict(testdata.detector(NEW, LOCATIONS[NEW]), isAlarming=True)
    open_list(webui, admin)
    load(admin, write(tmp_path_factory, "alarming.json", {"version": FILE_VERSION, "devices": [alarming]}))
    ask = admin.locator(DIALOG, has_text="Alarming Devices in Import")
    ask.wait_for()
    ask.get_by_role("button", name="Clear Alarm State").click()
    finish_import(admin)
    assert dev_gg.device(NEW)["isAlarming"] is False


def test_delete_all_asks_first(webui, admin, dev_gg, ha_or_none, found):
    open_list(webui, admin)
    count = len(dev_gg.devices())
    assert count > 0
    admin.locator("button[aria-label='Delete all smoke detectors']").click(force=True)
    confirm = admin.locator(DIALOG, has_text="Delete all smoke detectors")
    confirm.wait_for()
    assert "%d smoke detector" % count in " ".join(confirm.inner_text().split())
    confirm.get_by_role("button", name="Cancel").click()
    confirm.wait_for(state="detached")
    assert len(dev_gg.devices()) == count, "Cancel keeps them"

    admin.locator("button[aria-label='Delete all smoke detectors']").click(force=True)
    confirm.wait_for()
    confirm.get_by_role("button", name="Delete all").click()
    end = time.time() + 20
    while dev_gg.devices() and time.time() < end:
        time.sleep(0.5)
    assert dev_gg.devices() == []
    if ha_or_none is not None:
        time.sleep(5)
        assert ha_or_none.entity_by_unique_id(haid.detector(NEW) + "_smoke") is None, "gone from Home Assistant"


def test_no_page_errors(webui):
    assert webui.errors == []
