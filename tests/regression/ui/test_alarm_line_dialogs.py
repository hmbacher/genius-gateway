"""Dialogs of the Alarm Lines page: add a line by hand (ID and name checked, cancel, save), edit a line the
gateway learned (its ID is locked), delete with confirmation. Made-up lines only; nothing is transmitted.
"""
import time

import pytest

from bench import testdata
from bench.testdata import LINE_FROM_PACKET
from bench.webui import CLICK_IN_ROW, DIALOG, dialog_text

pytestmark = pytest.mark.ui

PAGE = "/gateway/alarm-lines"
NEW, LEARNED, DELETED = 0x7E57A1BB, 0x7E57A1BC, 0x7E57A1BF
MANUAL, PACKET = 2, 1  # acquisition


@pytest.fixture(scope="module")
def made_up(webui, dev_gg):
    found = dev_gg.lines()
    dev_gg.set_lines(found + [testdata.alarm_line("Regression learned", LEARNED, LINE_FROM_PACKET, 0x12) |
                              {"acquisition": PACKET},
                              testdata.alarm_line("Regression to delete", DELETED)])
    time.sleep(1)
    yield
    webui.close()
    dev_gg.set_lines([line for line in dev_gg.lines() if not testdata.is_test_line(line["id"])])


def line(dev_gg, line_id):
    return next((x for x in dev_gg.lines() if x["id"] == line_id), None)


def open_page(webui, page):
    webui.goto(page, PAGE, "button[aria-label='Add alarm line']")


def shown(page):
    page.wait_for_timeout(500)  # error messages slide in and out
    return dialog_text(page)


def open_add(webui, admin):
    open_page(webui, admin)
    admin.locator("button[aria-label='Add alarm line']").click()
    dialog = admin.locator(DIALOG)
    dialog.wait_for()
    return dialog


def test_add_dialog_checks_id_and_name(webui, admin, made_up):
    dialog = open_add(webui, admin)
    save = dialog.get_by_role("button", name="Save")
    text = shown(admin)
    assert save.is_disabled()
    assert "The alarm line ID must be a valid number between 1 and 4294967294." in text
    assert "Please set a name of length between 1 and 100 characters." in text

    dialog.locator("#AlarmLineID").fill(str(NEW))
    dialog.locator("#AlarmLineName").fill("Regression dialog line")
    assert save.is_enabled()
    for value, message in ((LEARNED, "This alarm line ID is already registered."),
                           (4294967295, "The alarm line ID must be a valid number between 1 and 4294967294.")):
        dialog.locator("#AlarmLineID").fill(str(value))
        assert message in shown(admin)
        assert save.is_disabled()
    dialog.locator("#AlarmLineID").fill(str(NEW))
    dialog.locator("#AlarmLineName").fill("n" * 101)
    assert "Please set a name of length between 1 and 100 characters." in shown(admin)
    assert save.is_disabled()
    dialog.locator("#AlarmLineName").fill("n" * 100)
    assert save.is_enabled()

    dialog.get_by_role("button", name="Cancel").click()
    dialog.wait_for(state="detached")


def test_cancel_adds_nothing(webui, admin, dev_gg, made_up):
    dialog = open_add(webui, admin)
    dialog.locator("#AlarmLineID").fill(str(NEW))
    dialog.locator("#AlarmLineName").fill("Regression dialog line")
    dialog.get_by_role("button", name="Cancel").click()
    dialog.wait_for(state="detached")
    admin.wait_for_timeout(1000)
    assert line(dev_gg, NEW) is None


def test_add_dialog_adds_the_line(webui, admin, dev_gg, made_up):
    dialog = open_add(webui, admin)
    dialog.locator("#AlarmLineID").fill(str(NEW))
    dialog.locator("#AlarmLineName").fill("Regression dialog line")
    dialog.get_by_role("button", name="Save").click()
    dialog.wait_for(state="detached")
    admin.wait_for_timeout(1500)
    added = line(dev_gg, NEW)
    assert added is not None
    assert added["name"] == "Regression dialog line" and added["acquisition"] == MANUAL
    assert added["lineCodeSource"] == testdata.LINE_AUTOMATIC
    assert line(dev_gg, LEARNED) is not None and line(dev_gg, DELETED) is not None, "the others are kept"


def test_learned_line_keeps_its_id(webui, admin, dev_gg, made_up):
    open_page(webui, admin)
    assert admin.evaluate(CLICK_IN_ROW, [LEARNED, "Edit alarm line"])
    dialog = admin.locator(DIALOG)
    dialog.wait_for()
    assert dialog.locator("#AlarmLineID").is_disabled()
    assert "IDs of alarm lines discovered via Genius radio packet cannot be changed." in shown(admin)
    dialog.locator("#AlarmLineName").fill("Regression learned, renamed")
    dialog.get_by_role("button", name="Save").click()
    dialog.wait_for(state="detached")
    admin.wait_for_timeout(1500)
    edited = line(dev_gg, LEARNED)
    assert edited["name"] == "Regression learned, renamed"
    assert edited["acquisition"] == PACKET, "still learned from a packet"
    assert (edited["lineCodeSource"], edited["lineCode"]) == (LINE_FROM_PACKET, 0x12), "setting unchanged"


def test_delete_asks_first(webui, admin, dev_gg, made_up):
    open_page(webui, admin)
    assert admin.evaluate(CLICK_IN_ROW, [DELETED, "Delete alarm line"])
    confirm = admin.locator(DIALOG, has_text="Confirm deletion")
    confirm.wait_for()
    assert '"Regression to delete (%d)"' % DELETED in " ".join(confirm.inner_text().split())
    confirm.get_by_role("button", name="Abort").click()
    confirm.wait_for(state="detached")
    admin.wait_for_timeout(1000)
    assert line(dev_gg, DELETED) is not None, "Abort keeps it"

    assert admin.evaluate(CLICK_IN_ROW, [DELETED, "Delete alarm line"])
    confirm.wait_for()
    confirm.get_by_role("button", name="Yes").click()
    confirm.wait_for(state="detached")
    admin.wait_for_timeout(1500)
    assert line(dev_gg, DELETED) is None
    assert line(dev_gg, NEW) is not None and line(dev_gg, LEARNED) is not None, "only that one"


def test_no_page_errors(webui):
    assert webui.errors == []
