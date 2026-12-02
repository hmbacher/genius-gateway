"""Dialogs and flows of the smoke detector list: add a detector by hand, change the order by dragging, the
activity log, the details and their status reset, delete with confirmation. Nothing is transmitted.

Made-up detectors only. The one added through the dialog gets its ID from the web interface (a time stamp):
it is made up by its serial numbers and removed by them.
"""
import datetime
import re
import time

import pytest

from bench import testdata
from bench.cleanup import remove_test_data
from bench.webui import CARDS, DIALOG, ROWS, dialog_text

pytestmark = pytest.mark.ui

LIST = "/gateway/smoke-detectors"
A, B, C, LOG = 900282, 900283, 900284, 900285
LOCATIONS = {A: "Regression Order A", B: "Regression Order B", C: "Regression Order C", LOG: "Regression Log"}
ADDED_SD, ADDED_RM, ADDED_LOCATION = 80900281, 70900281, "Regression Dialog"
READOUTS = 51
FIRST_READOUT = datetime.datetime(2026, 5, 4, 10, 0, tzinfo=datetime.timezone.utc)
READOUT, STATUS_RESET = 1, 3          # event types of the activity log
BATTERY_LOW = 0x04


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def last_readout():
    return iso(FIRST_READOUT + datetime.timedelta(minutes=READOUTS - 1))


@pytest.fixture(scope="module")
def made_up(webui, dev_gg, ha_or_none):
    for device_id in (A, B, C):
        dev_gg.put_device(testdata.detector(device_id, LOCATIONS[device_id], radio_model=testdata.RM_FM_BASIS_X))
        time.sleep(0.5)
    log = testdata.read_out_detector(LOG, LOCATIONS[LOG], testdata.RM_FM_PRO_X, testdata.TEST_LINE, "A", 1)
    log["smokeDetector"]["batteryLowFault"] = True
    for i in range(READOUTS):  # every newer readout is an entry of the activity log
        log["readoutTime"] = iso(FIRST_READOUT + datetime.timedelta(minutes=i))
        dev_gg.put_device(log)
        time.sleep(0.2)
    time.sleep(3)
    yield
    webui.close()  # no page may reload lists while the test data is deleted
    remove_test_data(dev_gg, ha_or_none, list(LOCATIONS.values()) + [ADDED_LOCATION])


def row(page, location):
    """The desktop row of a smoke detector in the list."""
    return page.locator("xpath=//div[contains(@class,'md:grid')][.//div[normalize-space()='%s']]" % location)


def press(page, location, button):
    """Click a button of a row - as a user does, without forcing it: the list must not present its rows as
    disabled (see test_list_is_not_announced_as_disabled)."""
    row(page, location).locator("button[aria-label='%s']" % button).click()


def open_list(webui, page):
    webui.goto(page, LIST, ROWS)


def by_serial(dev_gg, serial):
    return next((d for d in dev_gg.devices() if d["smokeDetector"]["sn"] == serial), None)


# -- add by hand -------------------------------------------------------------------------------------------


def open_add_dialog(webui, admin):
    open_list(webui, admin)
    admin.locator("button[aria-label='Add smoke detector']").click()
    dialog = admin.locator(DIALOG)
    dialog.wait_for()
    assert dialog.locator("h2").inner_text().strip() == "Add smoke detector"
    return dialog


def fill(dialog, sd, rm, location):
    dialog.locator("#smokeDetectorSN").fill(str(sd))
    dialog.locator("#radioModuleModel").select_option(label="FM.Pro X")
    dialog.locator("#radioModuleSN").fill(str(rm))
    dialog.locator("#location").fill(location)


def shown(page):
    """The text of the dialog once the error messages have slid in or out (300 ms)."""
    page.wait_for_timeout(500)
    return dialog_text(page)


def test_add_dialog_needs_serial_numbers_and_location(webui, admin, made_up):
    dialog = open_add_dialog(webui, admin)
    save = dialog.get_by_role("button", name="Save")
    text = shown(admin)
    assert save.is_disabled()
    assert "The serial number must be a valid number between 1 and 4294967294." in text
    assert "Please set a location of length between 1 and 40 characters." in text

    fill(dialog, ADDED_SD, ADDED_RM, ADDED_LOCATION)
    assert save.is_enabled()
    text = shown(admin)
    assert "The serial number must be a valid number" not in text and "Please set a location" not in text

    dialog.locator("#smokeDetectorSN").fill(str(80000000 + A))
    assert "This smoke detector serial number is already used by another device." in shown(admin)
    assert save.is_disabled()
    dialog.locator("#smokeDetectorSN").fill(str(ADDED_SD))
    dialog.locator("#radioModuleSN").fill(str(70000000 + A))
    assert "This radio module serial number is already used by another device." in shown(admin)
    assert save.is_disabled()
    dialog.locator("#radioModuleSN").fill("4294967295")
    assert "The serial number must be a valid number between 1 and 4294967294." in shown(admin)
    dialog.locator("#radioModuleSN").fill(str(ADDED_RM))
    dialog.locator("#location").fill("")
    assert save.is_disabled()


def test_add_dialog_cancel_adds_nothing(webui, admin, dev_gg, made_up):
    dialog = open_add_dialog(webui, admin)
    fill(dialog, ADDED_SD, ADDED_RM, ADDED_LOCATION)
    count = len(dev_gg.devices())
    dialog.get_by_role("button", name="Cancel").click()
    dialog.wait_for(state="detached")
    admin.wait_for_timeout(1000)
    assert len(dev_gg.devices()) == count and by_serial(dev_gg, ADDED_SD) is None


def test_add_dialog_adds_the_detector(webui, admin, dev_gg, made_up):
    dialog = open_add_dialog(webui, admin)
    fill(dialog, ADDED_SD, ADDED_RM, ADDED_LOCATION)
    dialog.get_by_role("button", name="Save").click()
    dialog.wait_for(state="detached")
    end = time.time() + 10
    while by_serial(dev_gg, ADDED_SD) is None and time.time() < end:
        time.sleep(0.5)
    added = by_serial(dev_gg, ADDED_SD)
    assert added is not None
    assert added["id"] != 0 and not testdata.is_test_device(added["id"]), "the ID comes from the web interface"
    assert added["location"] == ADDED_LOCATION and added["registration"] == 2, "registered by hand"
    assert added["smokeDetector"]["model"] == testdata.SD_GENIUS_PLUS_X
    assert added["radioModule"]["model"] == testdata.RM_FM_PRO_X and added["radioModule"]["sn"] == ADDED_RM
    assert [e["type"] for e in added["events"]] == [0], "the log starts with the creation"
    assert row(admin, ADDED_LOCATION).count() == 1, "the list shows it without a reload"


# -- order -------------------------------------------------------------------------------------------------


def order(dev_gg):
    return [d["id"] for d in dev_gg.devices() if d["id"] in (A, B, C)]


def shown_order(page):
    names = [LOCATIONS[i] for i in (A, B, C)]
    return [t.strip() for t in page.locator("div.md\\:grid div.font-bold").all_inner_texts() if t.strip() in names]


def test_list_is_not_announced_as_disabled(webui, admin, made_up):
    """The drag-and-drop library keeps dragging off until a grip is held, and used to mark the whole list
    aria-disabled meanwhile: a screen reader then announced every button of every row as disabled."""
    open_list(webui, admin)
    lists = admin.locator("section[role=list]")
    assert lists.count() >= 1, "the list of smoke detectors is a list"
    assert admin.locator("section[role=list][aria-disabled='true']").count() == 0
    assert admin.locator("[aria-disabled='true'] button[aria-label='Edit smoke detector']").count() == 0
    button = row(admin, LOCATIONS[A]).locator("button[aria-label='Edit smoke detector']")
    assert button.is_enabled()
    button.click()  # not forced
    dialog = admin.locator(DIALOG)
    dialog.wait_for(timeout=10000)
    dialog.get_by_role("button", name="Cancel").click()
    dialog.wait_for(state="detached")


def test_dragging_changes_the_order(webui, admin, dev_gg, made_up):
    assert order(dev_gg) == [A, B, C]
    open_list(webui, admin)
    handle = row(admin, LOCATIONS[C]).locator("xpath=./div[1]")  # the grip
    target = row(admin, LOCATIONS[A]).bounding_box()
    box = handle.bounding_box()
    admin.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    admin.mouse.down()
    admin.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2 - 10, steps=5)
    admin.mouse.move(box["x"] + box["width"] / 2, target["y"] + 5, steps=25)
    admin.wait_for_timeout(300)
    admin.mouse.up()
    admin.wait_for_timeout(1500)
    assert shown_order(admin) == [LOCATIONS[C], LOCATIONS[A], LOCATIONS[B]]
    assert order(dev_gg) == [C, A, B], "the gateway keeps the new order"

    open_list(webui, admin)
    assert shown_order(admin) == [LOCATIONS[C], LOCATIONS[A], LOCATIONS[B]], "also after a reload"


# -- activity log ------------------------------------------------------------------------------------------


def test_activity_log_keeps_the_newest_50_entries(dev_gg, made_up):
    events = dev_gg.device(LOG)["events"]
    assert len(events) == 50
    assert {e["type"] for e in events} == {READOUT}, "the creation is pushed out"
    assert events[-1]["time"] == last_readout()


def test_activity_log_dialog_shows_them_newest_first(webui, admin, made_up):
    open_list(webui, admin)
    press(admin, LOCATIONS[LOG], "Show activity log")
    dialog = admin.locator(DIALOG)
    dialog.wait_for()
    assert "Activity of device %s" % LOCATIONS[LOG] in dialog_text(admin)
    rows = dialog.locator("tbody tr")
    assert rows.count() == 50
    texts = rows.all_inner_texts()
    assert all("Acoustic readout" in t for t in texts)
    times = [re.search(r"\d{1,2}:\d{2}:\d{2}", t).group(0).zfill(8) for t in texts]
    assert times == sorted(times, reverse=True), "newest first"

    dialog.locator("label", has_text="Alarms only").locator("input").check()
    assert "No alarms" in dialog_text(admin)
    dialog.get_by_role("button", name="Close").first.click()
    dialog.wait_for(state="detached")


# -- details and status reset ------------------------------------------------------------------------------


def open_details(webui, admin):
    open_list(webui, admin)
    press(admin, LOCATIONS[LOG], "Device details")
    dialog = admin.locator(DIALOG)
    dialog.wait_for()
    return dialog


def test_details_of_a_read_out_fm_pro_x(webui, admin, made_up):
    dialog = open_details(webui, admin)
    text = dialog_text(admin)
    for expected in ("Device Details", "Model Genius Plus X", "Serial Number %d" % (80000000 + LOG),
                     "Model FM.Pro X", "Serial Number %d" % (70000000 + LOG),
                     "Last Seen Not heard since the gateway started", "Line ID %d" % testdata.TEST_LINE,
                     "Line A.1", "Readout Findings"):
        assert expected in text, expected
    assert dialog.get_by_role("button", name="Reset Status").count() == 1, "a fault is active"
    dialog.get_by_role("button", name="Close").first.click()
    dialog.wait_for(state="detached")


def test_status_reset_from_the_details(webui, admin, dev_gg, made_up):
    flags = {s["flag"]: s for s in dev_gg.device(LOG)["status"]}
    assert flags[BATTERY_LOW]["active"] is True
    dialog = open_details(webui, admin)
    dialog.get_by_role("button", name="Reset Status").click()
    confirm = admin.locator(DIALOG, has_text="Reset smoke detector status")
    confirm.wait_for()
    assert "read Unknown, not OK" in " ".join(confirm.inner_text().split())
    confirm.get_by_role("button", name="Reset").click()
    admin.wait_for_timeout(1500)
    device = dev_gg.device(LOG)
    flags = {s["flag"]: s for s in device["status"]}
    assert flags.get(BATTERY_LOW, {}).get("active") is not True, "unknown now"
    assert device["events"][-1]["type"] == STATUS_RESET and len(device["events"]) == 50


def test_guest_details_are_read_only(webui, guest, made_up):
    webui.goto(guest, "/", CARDS)
    guest.locator("button[aria-label='Open details of %s']" % LOCATIONS[LOG]).click()
    dialog = guest.locator(DIALOG)
    dialog.wait_for()
    assert "Device Details" in dialog_text(guest)
    for button in ("Edit", "Reset Status", "Update"):
        assert dialog.get_by_role("button", name=button).count() == 0, button
    dialog.get_by_role("button", name="Close").first.click()


def test_admin_details_from_the_overview_offer_edit(webui, admin, made_up):
    webui.goto(admin, "/", CARDS)
    admin.locator("button[aria-label='Open details of %s']" % LOCATIONS[LOG]).click()
    dialog = admin.locator(DIALOG)
    dialog.wait_for()
    assert dialog.get_by_role("button", name="Edit").count() == 1
    dialog.get_by_role("button", name="Close").first.click()


def test_guest_cannot_open_the_list(webui, guest, made_up):
    guest.goto(webui.base + LIST, wait_until="domcontentloaded")
    guest.wait_for_url(webui.base + "/", timeout=10000)


# -- delete ------------------------------------------------------------------------------------------------


def test_delete_asks_first(webui, admin, dev_gg, made_up):
    open_list(webui, admin)
    added = by_serial(dev_gg, ADDED_SD)
    assert added is not None
    press(admin, ADDED_LOCATION, "Delete smoke detector")
    confirm = admin.locator(DIALOG, has_text="Confirm to delete Genius device")
    confirm.wait_for()
    assert '"%d (%s)"' % (ADDED_SD, ADDED_LOCATION) in " ".join(confirm.inner_text().split())
    confirm.get_by_role("button", name="Abort").click()
    confirm.wait_for(state="detached")
    assert by_serial(dev_gg, ADDED_SD) is not None, "Abort keeps it"

    press(admin, ADDED_LOCATION, "Delete smoke detector")
    confirm.wait_for()
    confirm.get_by_role("button", name="Yes").click()
    confirm.wait_for(state="detached")
    end = time.time() + 10
    while by_serial(dev_gg, ADDED_SD) is not None and time.time() < end:
        time.sleep(0.5)
    assert by_serial(dev_gg, ADDED_SD) is None
    # the page takes the row out when the gateway has answered its request - a moment after the list changed
    row(admin, ADDED_LOCATION).first.wait_for(state="detached", timeout=5000)
    assert row(admin, ADDED_LOCATION).count() == 0, "gone from the list without a reload"


def test_no_page_errors(webui):
    assert webui.errors == []
