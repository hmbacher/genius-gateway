"""Dialogs of the Alarm Lines page: add a line by hand (ID and name checked, cancel, save - the line is listed
as not registered and its adoption opens), adopt it with a line test the simulator starts, forget a line that
is not registered, edit a registered line (its ID is locked, its colour is set), delete with confirmation.
Made-up lines only; Dev-GG transmits the stop of the line tests that proved the adoptions.
"""
import re
import time

import pytest

from bench import adoption, testdata
from bench.testdata import LINE_FROM_PACKET
from bench.webui import CLICK_IN_ROW, DIALOG, dialog_text

pytestmark = pytest.mark.ui

PAGE = "/gateway/alarm-lines"
NEW, LEARNED, DELETED, HEARD = 0x7E57A1BB, 0x7E57A1BC, 0x7E57A1BF, 0x7E57A1BA
MANUAL, PACKET = 2, 1  # acquisition
ADOPT_DIALOG = "[data-testid=adopt-dialog]"
NOT_REGISTERED = "[data-testid=not-registered-line][data-line-id='%d']"


@pytest.fixture(scope="module")
def made_up(webui, dev_gg, register_lines):
    """Two lines of the gateway - one heard in a packet, one to delete - and one that is only listed."""
    found = dev_gg.lines()
    register_lines(found + [testdata.alarm_line("Regression learned", LEARNED, LINE_FROM_PACKET, 0x12) |
                            {"acquisition": PACKET},
                            testdata.alarm_line("Regression to delete", DELETED)])
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Line %d" % HEARD, HEARD, LINE_FROM_PACKET, 0x24) |
                                       {"acquisition": PACKET}])
    time.sleep(1)
    yield
    webui.close()
    dev_gg.request("POST", adoption.CANCEL)
    adoption.wait_idle(dev_gg)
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
    for value, message in ((LEARNED, "An alarm line with this ID is on the list already."),
                           (HEARD, "An alarm line with this ID is on the list already."),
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


def test_add_dialog_lists_the_line_and_opens_its_adoption(webui, admin, dev_gg, made_up):
    """A line that is added is not one of the gateway yet: the dialog says so, and the adoption opens."""
    dialog = open_add(webui, admin)
    assert "A new alarm line is not registered yet: you are asked to adopt it next." in shown(admin)
    assert admin.locator("[data-testid=color-picker]").count() == 0, "the gateway proposes the colour"
    dialog.locator("#AlarmLineID").fill(str(NEW))
    dialog.locator("#AlarmLineName").fill("Regression dialog line")
    dialog.get_by_role("button", name="Save").click()
    waiting = admin.locator(ADOPT_DIALOG + "[data-phase=waiting]")
    waiting.wait_for(timeout=15000)
    added = line(dev_gg, NEW)
    assert added is not None and added["registered"] is False
    assert added["name"] == "Regression dialog line" and added["acquisition"] == MANUAL
    assert added["lineCodeSource"] == testdata.LINE_AUTOMATIC
    assert line(dev_gg, LEARNED) is not None and line(dev_gg, DELETED) is not None, "the others are kept"
    assert adoption.state(dev_gg)["lineId"] == NEW, "the gateway waits for the test of this line"
    text = " ".join(waiting.inner_text().split())
    assert ("To prove that the smoke detectors of this alarm line are in your hands, start a line test or a "
            "network test at one of them now.") in text
    assert re.match(r"^(5:00|4:\d\d)$", admin.locator("[data-testid=adopt-countdown]").inner_text().strip())

    waiting.get_by_role("button", name="Cancel").click()
    admin.locator(ADOPT_DIALOG).wait_for(state="detached")
    admin.wait_for_timeout(1500)
    assert adoption.state(dev_gg)["active"] is False, "closing the dialog ends the adoption"
    assert line(dev_gg, NEW)["registered"] is False
    row = admin.locator(NOT_REGISTERED % NEW)
    row.wait_for(timeout=10000)
    assert "Regression dialog line" in row.inner_text()


def test_lines_that_are_not_registered_are_listed_apart(webui, admin, dev_gg, made_up):
    open_page(webui, admin)
    section = admin.locator("[data-testid=not-registered-lines]")
    section.wait_for(timeout=10000)
    # Dev-GG lists the lines it hears around it as well: the made-up ones are among them
    listed = sorted(x["id"] for x in dev_gg.lines() if not x["registered"])
    assert admin.locator("[data-testid=not-registered-count]").inner_text().strip() == str(len(listed))
    ids = admin.locator("[data-testid=not-registered-line]").evaluate_all("els => els.map(e => +e.dataset.lineId)")
    assert sorted(ids) == listed and {NEW, HEARD} <= set(ids)
    heard = admin.locator(NOT_REGISTERED % HEARD)
    assert "Line %d" % HEARD in heard.inner_text() and "C.4" in heard.inner_text(), "its line setting is shown"
    assert heard.locator("button[aria-label='Start line test']").count() == 0, "nothing can be sent for it"
    assert heard.locator("button[aria-label='Edit alarm line']").count() == 0
    colour = heard.locator("[data-testid=line-colour]").evaluate("e => getComputedStyle(e).backgroundColor")
    assert colour not in ("rgba(0, 0, 0, 0)", "transparent"), "the bullet carries the colour of the line"
    # the lines of the gateway are in the list above, with their actions
    assert admin.locator("button[aria-label='Start line test'] >> visible=true").count() == 2


def test_adoption_by_a_line_test(webui, admin, dev_gg, simulator, made_up):
    """Adopt on the page, the start of a line test from a smoke detector of the line: the line moves up to the
    lines of the gateway."""
    open_page(webui, admin)
    admin.locator(NOT_REGISTERED % NEW).locator("button[aria-label='Adopt alarm line']").click()
    admin.locator(ADOPT_DIALOG + "[data-phase=waiting]").wait_for(timeout=15000)
    adoption.prove(simulator, NEW)
    adopted = admin.locator(ADOPT_DIALOG + "[data-phase=adopted]")
    adopted.wait_for(timeout=20000)
    assert "The alarm line is adopted. The gateway ends the test." in " ".join(adopted.inner_text().split())
    adopted.get_by_role("button", name="Close").click()
    admin.locator(ADOPT_DIALOG).wait_for(state="detached")
    assert line(dev_gg, NEW)["registered"] is True
    admin.locator(NOT_REGISTERED % NEW).wait_for(state="detached", timeout=10000)
    assert admin.locator("[data-testid=not-registered-count]").inner_text().strip() == \
        str(sum(1 for x in dev_gg.lines() if not x["registered"]))
    assert admin.evaluate(CLICK_IN_ROW, [NEW, "Edit alarm line"]), "the line is in the list of the gateway"
    dialog = admin.locator(DIALOG)
    dialog.wait_for()
    dialog.get_by_role("button", name="Cancel").click()
    dialog.wait_for(state="detached")
    adoption.wait_idle(dev_gg)


def test_forget_asks_first(webui, admin, dev_gg, made_up):
    open_page(webui, admin)
    row = admin.locator(NOT_REGISTERED % HEARD)
    row.locator("button[aria-label='Forget alarm line']").click()
    confirm = admin.locator(DIALOG, has_text="Forget alarm line")
    confirm.wait_for()
    text = " ".join(confirm.inner_text().split())
    assert '"Line %d (%d)"' % (HEARD, HEARD) in text and "It is listed again when the gateway hears it." in text
    confirm.get_by_role("button", name="Abort").click()
    confirm.wait_for(state="detached")
    admin.wait_for_timeout(1000)
    assert line(dev_gg, HEARD) is not None, "Abort keeps it"

    row.locator("button[aria-label='Forget alarm line']").click()
    confirm.wait_for()
    confirm.get_by_role("button", name="Yes").click()
    confirm.wait_for(state="detached")
    admin.wait_for_timeout(1500)
    assert line(dev_gg, HEARD) is None
    assert admin.locator(NOT_REGISTERED % HEARD).count() == 0, "gone from the page"
    assert line(dev_gg, NEW) is not None and line(dev_gg, LEARNED) is not None, "only that one"


def test_lines_that_are_not_registered_fit_a_phone(webui, admin_credentials, dev_gg, made_up):
    if line(dev_gg, HEARD) is None:  # forgotten by the test before
        dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Line %d" % HEARD, HEARD, LINE_FROM_PACKET, 0x24) |
                                           {"acquisition": PACKET}])
    try:
        phone = webui.sign_in(*admin_credentials, width=390, height=1400)
        open_page(webui, phone)
        row = phone.locator(NOT_REGISTERED % HEARD)
        row.wait_for(timeout=10000)
        phone.wait_for_timeout(5000)  # the notification about the connection is gone
        overflow = phone.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1, "the page scrolls sideways by %d px" % overflow
        assert "Line %d" % HEARD in row.inner_text() and "C.4" in row.inner_text()
        for part in (row, row.locator("button[aria-label='Adopt alarm line']"),
                     row.locator("button[aria-label='Forget alarm line']")):
            box = part.bounding_box()
            assert part.is_visible() and box["x"] >= 0 and box["x"] + box["width"] <= 390, box
        # the adoption dialog fits as well
        row.locator("button[aria-label='Adopt alarm line']").click()
        waiting = phone.locator(ADOPT_DIALOG + "[data-phase=waiting]")
        waiting.wait_for(timeout=10000)
        box = phone.locator(ADOPT_DIALOG + " > div").bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 390 and box["y"] >= 0, box
        waiting.get_by_role("button", name="Cancel").click()
        phone.locator(ADOPT_DIALOG).wait_for(state="detached")
    finally:
        dev_gg.request("POST", adoption.CANCEL)
        adoption.wait_idle(dev_gg)


def test_registered_line_keeps_its_id(webui, admin, dev_gg, made_up):
    open_page(webui, admin)
    assert admin.evaluate(CLICK_IN_ROW, [LEARNED, "Edit alarm line"])
    dialog = admin.locator(DIALOG)
    dialog.wait_for()
    assert dialog.locator("#AlarmLineID").is_disabled()
    assert "The ID of a registered alarm line cannot be changed." in shown(admin)
    dialog.locator("#AlarmLineName").fill("Regression learned, renamed")
    dialog.get_by_role("button", name="Save").click()
    dialog.wait_for(state="detached")
    admin.wait_for_timeout(1500)
    edited = line(dev_gg, LEARNED)
    assert edited["name"] == "Regression learned, renamed"
    assert edited["acquisition"] == PACKET, "still learned from a packet"
    assert (edited["lineCodeSource"], edited["lineCode"]) == (LINE_FROM_PACKET, 0x12), "setting unchanged"
    assert edited["registered"] is True


def LINE_COLOURS_SHOWN(swatches):
    return swatches.evaluate_all("els => els.map(e => e.dataset.color)")


def test_colour_of_a_line_is_set_in_its_edit_dialog(webui, admin, dev_gg, made_up):
    """One of the proposed colours with a click, any other one typed; something that is no colour is refused."""
    before = line(dev_gg, LEARNED)["color"]
    taken = {x["color"] for x in dev_gg.lines()}
    open_page(webui, admin)
    assert admin.evaluate(CLICK_IN_ROW, [LEARNED, "Edit alarm line"])
    dialog = admin.locator(DIALOG)
    dialog.wait_for()
    swatches = dialog.locator("[data-testid=color-swatch]")
    assert swatches.count() == 16
    assert dialog.locator("[data-testid=color-swatch][aria-checked=true]").get_attribute("data-color") == before
    assert dialog.locator("[data-testid=color-text]").input_value() == before
    # a colour another line has is marked, and that line is named once the colour is picked
    other = next(x for x in dev_gg.lines() if x["id"] != LEARNED and x["color"] in LINE_COLOURS_SHOWN(swatches))
    has = dialog.locator("[data-testid=color-swatch][data-color='%s']" % other["color"])
    assert has.get_attribute("data-taken") == "true"
    assert dialog.locator("[data-testid=color-taken]").count() == 0
    has.click()
    assert dialog.locator("[data-testid=color-taken]").inner_text() == "Also the colour of %s." % other["name"]
    assert dialog.locator("[data-testid=color-picker] .tooltip[data-tip*='#']").count() == 0, "no tooltip on a colour"
    free = next(c for c in swatches.evaluate_all("els => els.map(e => e.dataset.color)") if c not in taken)
    dialog.locator("[data-testid=color-swatch][data-color='%s']" % free).click()
    assert dialog.locator("[data-testid=color-text]").input_value() == free
    assert dialog.locator("[data-testid=color-taken]").count() == 0
    dialog.get_by_role("button", name="Save").click()
    dialog.wait_for(state="detached")
    admin.wait_for_timeout(1500)
    assert line(dev_gg, LEARNED)["color"] == free

    assert admin.evaluate(CLICK_IN_ROW, [LEARNED, "Edit alarm line"])
    dialog.wait_for()
    text = dialog.locator("[data-testid=color-text]")
    save = dialog.get_by_role("button", name="Save")
    text.fill("#12")
    assert "Please give the colour as #rrggbb." in shown(admin)
    assert save.is_disabled()
    text.fill("#fefefe")
    assert "Hard to see in the light design." in shown(admin), "a colour of one's own is taken, with a warning"
    assert save.is_enabled()
    text.fill("")
    text.press_sequentially("#c2410c", delay=60)  # typed: no colour until its last character
    assert text.input_value() == "#c2410c" and save.is_enabled()
    assert admin.locator("[data-testid=color-warning]").count() == 0
    assert dialog.locator("[data-testid=color-swatch][aria-checked=true]").count() == 0, "none of the proposed ones"
    save.click()
    dialog.wait_for(state="detached")
    admin.wait_for_timeout(1500)
    assert line(dev_gg, LEARNED)["color"] == "#c2410c"
    bullet = admin.evaluate("""id => { for (const b of document.querySelectorAll("[data-testid=line-colour]")) {
        let row = b; while (row && !(row.innerText || '').includes(String(id))) row = row.parentElement;
        if (row && b.offsetParent) return getComputedStyle(b).backgroundColor; } return null; }""", LEARNED)
    assert bullet == "rgb(194, 65, 12)", "the list shows the colour"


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
    assert line(dev_gg, NEW)["registered"] is True, "what is registered stays so when another line goes"


def test_no_page_errors(webui):
    assert webui.errors == []
