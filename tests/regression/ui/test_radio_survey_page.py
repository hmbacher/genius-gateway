"""The Radio Survey page (Gateway > Radio Survey): map and matrix of the smoke detectors, a smoke detector
dragged to its place, the lock, back to the rings, what the line test button offers, and that the page is
for administrators.

Three made-up smoke detectors on two made-up alarm lines. Nothing is transmitted: the confirmation of the
line test is aborted and the Signal Probe is never started. The arrangement of the map and the lock of
Dev-GG are put back as they were found; its survey is not cleared. What the page shows of a survey - links,
signal, weak spots - is tested with frames over the air (rf/test_radio_survey_radio.py covers the gateway).
"""
import time

import pytest

from bench import testdata
from bench.cleanup import remove_test_data
from bench.simulator import module_of
from bench.webui import DIALOG, dialog_text

pytestmark = pytest.mark.ui

PAGE = "/gateway/radio-survey"
SURVEY = "/rest/radio-survey"
POSITIONS = SURVEY + "/positions"
STAGE, STATS, DETAILS = "[data-testid=survey-stage]", "[data-testid=survey-stats]", "[data-testid=survey-details]"
MAP = "[aria-label='Radio map']"
CY = "document.querySelector(\"[aria-label='Radio map']\")._cyreg.cy"
LINE_A, LINE_B = testdata.TEST_LINE + 0x15, testdata.TEST_LINE + 0x16
DETECTORS = [(900261, "Regression Survey Hall", LINE_A), (900262, "Regression Survey Attic", LINE_A),
             (900263, "Regression Survey Annex", LINE_B)]
HALL, ATTIC, ANNEX = (str(module_of(d[0])) for d in DETECTORS)
LINE_TEST = "button[aria-label='Start a line test']"


def put_back(gg, found):
    gg.post(POSITIONS, {"reset": True, "locked": found["locked"]})
    for i in range(0, len(found["positions"]), 40):
        gg.post(POSITIONS, {"positions": found["positions"][i:i + 40]})


@pytest.fixture(scope="module")
def detectors(webui, dev_gg, ha_or_none):
    remove_test_data(dev_gg, ha_or_none)
    found = dev_gg.get(SURVEY)
    dev_gg.post(POSITIONS, {"reset": True, "locked": False})  # the rings, whatever Dev-GG had
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Regression Survey House", LINE_A),
                                       testdata.alarm_line("Regression Survey Annex", LINE_B)])
    time.sleep(1)
    for device_id, location, line_id in DETECTORS:
        dev_gg.put_device(testdata.detector(device_id, location, line_id=line_id))
        time.sleep(0.4)
    time.sleep(3)
    yield
    webui.close()  # no page may reload lists while the test data is deleted
    remove_test_data(dev_gg, ha_or_none, [d[1] for d in DETECTORS])
    put_back(dev_gg, found)


@pytest.fixture(scope="module")
def page(webui, admin_credentials, detectors):
    return webui.sign_in(*admin_credentials, width=1500, height=1100)


def open_map(webui, page):
    webui.goto(page, PAGE, STAGE, settle=500)
    page.wait_for_function("() => { const el = document.querySelector(\"[aria-label='Radio map']\");"
                           " return el && el._cyreg && el._cyreg.cy && el._cyreg.cy.nodes().length > 0; }",
                           timeout=30000)
    page.wait_for_timeout(1000)


def place_of(page, node):
    return page.evaluate("(id) => { const p = %s.getElementById(id).position(); return [p.x, p.y]; }" % CY, node)


def drag(page, node, dx, dy):
    """Drag a node of the map with the mouse, as a user does."""
    at = page.evaluate("(id) => %s.getElementById(id).renderedPosition()" % CY, node)
    box = page.locator(MAP).bounding_box()
    x, y = box["x"] + at["x"], box["y"] + at["y"]
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx / 2, y + dy / 2, steps=5)
    page.mouse.move(x + dx, y + dy, steps=5)
    page.mouse.up()
    page.wait_for_timeout(1500)


def expected_nodes(dev_gg):
    """The gateway and every registered smoke detector with a radio module."""
    return 1 + sum(1 for d in dev_gg.devices() if (d.get("radioModule") or {}).get("sn"))


def test_menu_leads_to_the_page(webui, page):
    webui.goto(page, "/", "body", settle=1000)
    link = page.locator("a[href='/gateway/radio-survey']")
    if not link.first.is_visible():
        page.get_by_text("Gateway", exact=True).first.click()
    link.first.click()
    page.wait_for_selector(STAGE, timeout=30000)
    assert page.url.endswith(PAGE)


def test_map_shows_the_gateway_and_every_registered_smoke_detector(webui, page, dev_gg):
    open_map(webui, page)
    assert page.evaluate(CY + ".nodes('[kind = \"own\"]').length") + 1 == expected_nodes(dev_gg)
    assert page.evaluate(CY + ".nodes('[kind = \"gw\"]').length") == 1
    labels = page.evaluate(CY + ".nodes().map(n => n.data('label'))")
    for _, location, _ in DETECTORS:
        assert location in labels
    box = page.locator(MAP).bounding_box()
    assert box["height"] > 400 and box["width"] > 400, "the map has room"
    assert "smoke detector" in page.locator(STATS).inner_text()
    assert webui.errors == []


def test_alarm_lines_without_a_line_test_are_named(webui, page):
    open_map(webui, page)
    note = page.locator("[data-testid=survey-not-surveyed]").inner_text()
    assert "Regression Survey House" in note
    assert "Regression Survey Annex" not in note, "a line of one smoke detector has no links to survey"
    assert page.evaluate(CY + ".nodes('[?flag]').filter(n => n.data('label').startsWith('Regression')).length") == 0, \
        "no weak spots claimed for a line that was never surveyed"


def test_one_alarm_line_shows_its_smoke_detectors_only(webui, page):
    open_map(webui, page)
    page.locator("select[aria-label='Alarm line']").select_option(value=str(LINE_A))
    page.wait_for_timeout(1200)
    labels = page.evaluate(CY + ".nodes('[kind = \"own\"]').map(n => n.data('label'))")
    assert sorted(labels) == ["Regression Survey Attic", "Regression Survey Hall"]


def test_selecting_a_smoke_detector_shows_its_details(webui, page):
    open_map(webui, page)
    assert "No smoke detector selected" in page.locator(DETAILS).inner_text()
    page.evaluate("(id) => %s.getElementById(id).emit('tap')" % CY, HALL)
    page.wait_for_timeout(500)
    details = page.locator(DETAILS).inner_text()
    assert "Regression Survey Hall" in details and HALL in details
    assert page.evaluate(CY + ".nodes('.sel').length") == 1
    page.evaluate(CY + ".emit('tap')")  # a click on the background
    page.wait_for_timeout(400)
    assert "No smoke detector selected" in page.locator(DETAILS).inner_text()


def test_dragged_smoke_detector_keeps_its_place(webui, page, dev_gg):
    """The first move stores the place of everything on the map - the rings are not kept by the gateway -,
    and the place is the same after a reload."""
    open_map(webui, page)
    before = place_of(page, HALL)
    drag(page, HALL, 90, 60)
    moved = place_of(page, HALL)
    assert abs(moved[0] - before[0]) > 20 or abs(moved[1] - before[1]) > 20, "the node followed the mouse"
    stored = {str(p["sn"]): (p["x"], p["y"]) for p in dev_gg.get(SURVEY)["positions"]}
    assert len(stored) == page.evaluate(CY + ".nodes().length")
    assert abs(stored[HALL][0] - moved[0]) <= 1 and abs(stored[HALL][1] - moved[1]) <= 1
    attic = place_of(page, ATTIC)

    open_map(webui, page)
    again = place_of(page, HALL)
    assert abs(again[0] - moved[0]) <= 1 and abs(again[1] - moved[1]) <= 1
    assert [round(v) for v in place_of(page, ATTIC)] == [round(v) for v in attic], "the others stay where they were"


def test_locked_arrangement_cannot_be_dragged(webui, page, dev_gg):
    open_map(webui, page)
    page.get_by_label("Lock the arrangement").check()
    page.wait_for_timeout(1000)
    assert dev_gg.get(SURVEY)["locked"] is True
    before = place_of(page, ATTIC)
    drag(page, ATTIC, 80, 50)
    assert place_of(page, ATTIC) == before

    open_map(webui, page)
    assert page.get_by_label("Lock the arrangement").is_checked(), "the lock is the gateway's, not the browser's"
    page.get_by_label("Lock the arrangement").uncheck()
    page.wait_for_timeout(1000)
    assert dev_gg.get(SURVEY)["locked"] is False
    drag(page, ATTIC, 80, 50)
    assert place_of(page, ATTIC) != before


def test_back_to_the_rings_asks_first(webui, page, dev_gg):
    open_map(webui, page)
    assert dev_gg.get(SURVEY)["positions"] != []
    moved = place_of(page, HALL)
    page.get_by_role("button", name="Back to the rings").click()
    page.wait_for_selector(DIALOG)
    assert "places set by hand are lost" in dialog_text(page)
    page.get_by_role("button", name="Abort", exact=True).click()
    page.wait_for_timeout(600)
    assert dev_gg.get(SURVEY)["positions"] != [] and place_of(page, HALL) == moved

    page.get_by_role("button", name="Back to the rings").click()
    page.get_by_role("button", name="Yes", exact=True).click()
    page.wait_for_timeout(1500)
    assert dev_gg.get(SURVEY)["positions"] == []
    assert place_of(page, HALL) != moved
    assert page.get_by_role("button", name="Back to the rings").is_disabled(), "nothing left to discard"


def test_matrix_has_a_row_per_smoke_detector(webui, page):
    open_map(webui, page)
    page.locator("select[aria-label='View']").select_option("matrix")
    page.wait_for_timeout(800)
    rows = page.locator("table.matrix tbody tr")
    names = " ".join(rows.all_inner_texts())
    for _, location, _ in DETECTORS:
        assert location in names
    page.locator("table.matrix tbody tr th button", has_text="Regression Survey Annex").click()
    page.wait_for_timeout(400)
    assert "Regression Survey Annex" in page.locator(DETAILS + " h3").inner_text()
    assert page.locator("label", has_text="Lock the arrangement").count() == 0, "the map controls go with the map"


def test_line_test_needs_an_alarm_line_and_asks_first(webui, page, dev_gg):
    """Nothing is sent: the confirmation is aborted."""
    open_map(webui, page)
    assert page.locator(LINE_TEST).is_disabled(), "several alarm lines: one has to be chosen"
    page.locator("select[aria-label='Alarm line']").select_option(value=str(LINE_B))
    page.wait_for_timeout(1000)
    assert page.locator(LINE_TEST).is_enabled()
    page.locator(LINE_TEST).click()
    page.wait_for_selector(DIALOG)
    text = dialog_text(page)
    assert "Regression Survey Annex" in text and "90 seconds" in text
    page.get_by_role("button", name="Abort", exact=True).click()
    page.wait_for_timeout(800)
    assert page.locator("[data-testid=survey-run]").count() == 0
    assert dev_gg.get(SURVEY)["run"] == {"active": False}


def test_explanation_is_behind_the_info_icon(webui, page):
    open_map(webui, page)
    note = "Drag a smoke detector to place it."
    assert page.get_by_text(note).count() == 0
    page.locator("button[aria-label='About the radio survey']").click()
    assert page.get_by_text(note).is_visible()
    page.keyboard.press("Escape")


def test_page_fits_a_phone(webui, admin_credentials, detectors):
    phone = webui.sign_in(*admin_credentials, width=390, height=844)
    open_map(webui, phone)
    phone.wait_for_timeout(5000)  # the notification about the connection is gone
    overflow = phone.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 1, "the page scrolls sideways by %d px" % overflow
    box = phone.locator(MAP).bounding_box()
    assert box["width"] > 250 and box["height"] > 300


def test_non_admin_user_does_not_get_the_page(webui, guest):
    """Like the other pages of the Gateway menu it is listed there for everybody and opens for administrators."""
    guest.goto(webui.base + PAGE, wait_until="domcontentloaded")
    guest.wait_for_timeout(2500)
    assert guest.locator(STAGE).count() == 0
    assert not guest.url.endswith(PAGE)
