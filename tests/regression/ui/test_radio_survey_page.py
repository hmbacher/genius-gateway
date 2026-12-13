"""The Radio Survey page (Gateway > Radio Survey): map and matrix of the smoke detectors, a smoke detector
dragged to its place, the lock, back to the rings, what the line test button offers, the settings and the
legend that fold away, and that the page is for administrators.

Three made-up smoke detectors on two made-up alarm lines. Nothing is transmitted: the confirmation of the
line test is aborted and the Signal Probe is never started. The arrangement of the map and the lock of
Dev-GG are put back as they were found; its survey is not cleared. What the page makes of a survey - links
and what they are known from, reports of the radio link supervision, the count of questions, weak spots -
is tested with an answer of the gateway that the test writes itself (`with_survey`); that the gateway
collects it from frames over the air is the part of rf/test_radio_survey_radio.py.
"""
import faulthandler
import os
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
SETTINGS, LEGEND = "[data-testid=survey-settings]", "[data-testid=survey-legend]"
FOLD = " button.btn-circle.btn-sm"  # folds a section; the info icons in it are smaller buttons
INFO_TEXT = "[role=dialog]"
LOCKED = "[data-testid=survey-locked]"
VIEW = "select[aria-label='View']"
CY = "document.querySelector(\"[aria-label='Radio map']\")._cyreg.cy"
LINE_A, LINE_B = testdata.TEST_LINE + 0x15, testdata.TEST_LINE + 0x16
DETECTORS = [(900261, "Regression Survey Hall", LINE_A), (900262, "Regression Survey Attic", LINE_A),
             (900263, "Regression Survey Annex", LINE_B)]
HALL, ATTIC, ANNEX = (str(module_of(d[0])) for d in DETECTORS)
LINE_TEST = "button[aria-label='Start a line test']"


@pytest.fixture(autouse=True)
def no_endless_wait():
    """Now and then the page loses its browser process without a word, and a call to it waits for ever
    (seen at the tests that write the survey themselves). After five minutes in one test the run says where
    it waits (reports/hang-radio-survey-page.txt: the output of the run is captured) and ends - what it made
    up on Dev-GG is removed by the next run."""
    reports = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports")
    os.makedirs(reports, exist_ok=True)
    with open(os.path.join(reports, "hang-radio-survey-page.txt"), "a") as note:
        note.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), os.environ.get("PYTEST_CURRENT_TEST", "")))
        note.flush()
        faulthandler.dump_traceback_later(300, exit=True, file=note)
        yield
        faulthandler.cancel_dump_traceback_later()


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


def open_settings(page):
    """The settings are folded away when the page opens."""
    if page.locator(VIEW).count() == 0:
        page.locator(SETTINGS + FOLD).click()
        page.wait_for_selector(VIEW, timeout=5000)
        page.wait_for_timeout(500)


def open_map(webui, page, settings=True):
    webui.goto(page, PAGE, STAGE, settle=500)
    page.wait_for_function("() => { const el = document.querySelector(\"[aria-label='Radio map']\");"
                           " return el && el._cyreg && el._cyreg.cy && el._cyreg.cy.nodes().length > 0; }",
                           timeout=30000)
    page.wait_for_timeout(1000)
    if settings:
        open_settings(page)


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
    assert page.evaluate(CY + ".nodes('[kind = \"gw\"]')[0].data('label')") == "", "the logo needs no name"
    labels = page.evaluate(CY + ".nodes().map(n => n.data('label'))")
    for _, location, _ in DETECTORS:
        assert location in labels
    box = page.locator(MAP).bounding_box()
    assert box["height"] > 400 and box["width"] > 400, "the map has room"
    assert "smoke detector" in page.locator(STATS).inner_text()
    assert webui.errors == []


def test_settings_are_folded_away_until_asked_for(webui, page):
    open_map(webui, page, settings=False)
    assert page.locator(VIEW).count() == 0 and page.locator(SETTINGS + " input").count() == 0
    assert page.locator("[data-testid=survey-settings-summary]").inner_text() == "Map · All alarm lines"
    open_settings(page)
    assert page.locator(SETTINGS + " select").count() == 2
    assert page.locator(SETTINGS + " input.toggle").count() == 4, "switches, as on the other pages"
    assert page.locator(SETTINGS + " input.checkbox").count() == 0
    assert page.locator("[data-testid=survey-settings-summary]").count() == 0
    page.locator("select[aria-label='Alarm line']").select_option(value=str(LINE_B))
    page.locator(SETTINGS + FOLD).click()
    page.wait_for_timeout(600)
    assert page.locator("[data-testid=survey-settings-summary]").inner_text() == "Map · Regression Survey Annex"
    assert page.evaluate(CY + ".nodes('[kind = \"own\"]').length") == 1, "the choice holds while they are folded away"


def test_legend_is_below_the_map_and_folds_away(webui, page):
    open_map(webui, page, settings=False)
    legend, stage = page.locator(LEGEND), page.locator(STAGE)
    assert "Registered" in legend.inner_text(), "open at first"
    assert legend.bounding_box()["y"] >= stage.bounding_box()["y"] + stage.bounding_box()["height"]
    assert stage.bounding_box()["width"] > 950, "the map has the width"
    legend.locator(FOLD.strip()).click()
    page.wait_for_timeout(600)
    assert "Registered" not in legend.inner_text()
    assert "Legend" in legend.inner_text()


def info(page, section, label):
    """Open an info icon and return the text behind it."""
    page.keyboard.press("Escape")
    page.locator("%s button[aria-label='%s']" % (section, label)).click()
    page.wait_for_timeout(300)
    return page.locator(section + " " + INFO_TEXT).inner_text()


def test_legend_labels_are_short_and_the_rest_is_behind_info_icons(webui, page):
    open_map(webui, page, settings=False)
    legend = page.locator(LEGEND)
    labels = [line.strip() for line in legend.inner_text().splitlines() if line.strip()]
    assert labels == ["Legend", "Genius Gateway", "Registered smoke detector", "Unknown smoke detector",
                      "Smoke detector in alarm", "Smoke detector with a fault", "Weak spot",
                      "Good connection", "Fair connection", "Weak connection",
                      "Hear each other", "Heard in this direction only", "Reported missing"]
    assert legend.bounding_box()["height"] < 240, "no label takes more than a line on a wide screen"
    assert "not registered" in info(page, LEGEND, "About unknown smoke detectors")
    assert "falls apart" in info(page, LEGEND, "About weak spots")
    assert "does not hear" in info(page, LEGEND, "About links reported missing")
    page.keyboard.press("Escape")
    assert page.locator(INFO_TEXT).count() == 0
    # the ring of an unknown smoke detector is dashed, on the map and in the legend
    assert legend.locator("svg.dashes circle").get_attribute("stroke-dasharray")
    # the signal strength behind a quality is a tooltip
    tips = legend.locator("[data-tip]").evaluate_all("els => els.map(e => e.dataset.tip)")
    assert [("-70 dBm or better" in tips[0]), ("-70 to -80 dBm" in tips[1]), ("below -80 dBm" in tips[2])] == [True] * 3, tips
    # no line around a symbol but its own (a class named like one of the style library drew one)
    shadows = legend.locator("img.disc").evaluate_all("els => els.map(e => getComputedStyle(e).boxShadow)")
    assert sum(1 for shadow in shadows if shadow != "none") == 1, shadows  # the weak spot has its amber ring


def test_settings_look_like_the_other_forms(webui, page):
    """Labels in the size of a fieldset, and an info icon only where a switch needs a word."""
    open_map(webui, page)
    settings = page.locator(SETTINGS)
    assert settings.locator(".fieldset").count() == 1
    sizes = settings.locator("label.label").evaluate_all("els => [...new Set(els.map(e => getComputedStyle(e).fontSize))]")
    assert sizes == ["12px"], sizes
    assert settings.locator("button[aria-label^='About']").count() == 2
    assert "line test" in info(page, SETTINGS, "About marking weak spots")
    assert "dragged" in info(page, SETTINGS, "About locking the arrangement")
    # the icon is not part of the switch
    lock = page.get_by_label("Lock the arrangement", exact=True)
    assert not lock.is_checked()
    page.keyboard.press("Escape")
    assert not lock.is_checked() and page.locator(INFO_TEXT).count() == 0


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
    assert page.locator(DETAILS).count() == 0, "nothing selected, nothing in the way"
    page.evaluate("(id) => %s.getElementById(id).emit('tap')" % CY, HALL)
    page.wait_for_timeout(500)
    details = page.locator(DETAILS).inner_text()
    assert "Regression Survey Hall" in details and HALL in details
    assert page.evaluate(CY + ".nodes('.sel').length") == 1
    page.evaluate(CY + ".emit('tap')")  # a click on the background
    page.wait_for_timeout(400)
    assert page.locator(DETAILS).count() == 0


def test_details_float_on_the_map(webui, page):
    open_map(webui, page, settings=False)
    stage = page.locator(STAGE).bounding_box()
    assert stage["width"] > 950, "the map has the whole width"
    page.evaluate("(id) => %s.getElementById(id).emit('tap')" % CY, HALL)
    page.wait_for_timeout(500)
    box = page.locator(DETAILS).bounding_box()
    assert page.locator(STAGE).bounding_box() == stage, "the map keeps its size"
    assert stage["y"] <= box["y"] and box["y"] + box["height"] <= stage["y"] + stage["height"], "on the map"
    assert stage["x"] <= box["x"] and box["x"] + box["width"] <= stage["x"] + stage["width"]
    assert page.locator(DETAILS).get_attribute("data-place") is not None
    assert 250 < box["width"] < 350
    page.get_by_role("button", name="Close the details").click()
    page.wait_for_timeout(400)
    assert page.locator(DETAILS).count() == 0
    assert page.evaluate(CY + ".nodes('.sel').length") == 0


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
    assert page.locator(LOCKED).count() == 0
    page.get_by_label("Lock the arrangement").check()
    page.wait_for_timeout(1000)
    assert dev_gg.get(SURVEY)["locked"] is True
    assert page.locator(LOCKED).is_visible(), "the map says that dragging is switched off"
    before = place_of(page, ATTIC)
    drag(page, ATTIC, 80, 50)
    assert place_of(page, ATTIC) == before

    open_map(webui, page)
    assert page.get_by_label("Lock the arrangement").is_checked(), "the lock is the gateway's, not the browser's"
    assert page.locator(LOCKED).is_visible(), "also after the page was opened again"
    page.get_by_label("Lock the arrangement").uncheck()
    page.wait_for_timeout(1000)
    assert dev_gg.get(SURVEY)["locked"] is False
    assert page.locator(LOCKED).count() == 0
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


COVERED = """() => {
    const map = document.querySelector("[aria-label='Radio map']");
    const cy = map._cyreg.cy, origin = map.getBoundingClientRect();
    const d = document.querySelector('[data-testid=survey-details]').getBoundingClientRect();
    const r = { x1: d.left - origin.left, y1: d.top - origin.top, x2: d.right - origin.left, y2: d.bottom - origin.top };
    return cy.nodes('.sel').closedNeighborhood().nodes().filter(n => {
        const b = n.renderedBoundingBox({ includeLabels: true });
        return Math.min(b.x2, r.x2) > Math.max(b.x1, r.x1) && Math.min(b.y2, r.y2) > Math.max(b.y1, r.y1);
    }).map(n => n.data('label'));
}"""


def test_details_keep_clear_of_what_the_selection_highlights(webui, page, dev_gg):
    """Hall sits in the upper right corner of the map, where the details would go: they go elsewhere."""
    dev_gg.post(POSITIONS, {"positions": [{"sn": int(HALL), "x": 500, "y": -300},
                                          {"sn": int(ATTIC), "x": -500, "y": 300}]})
    try:
        open_map(webui, page, settings=False)
        page.evaluate("(id) => %s.getElementById(id).emit('tap')" % CY, HALL)
        page.wait_for_timeout(800)
        assert page.locator(DETAILS).get_attribute("data-place") not in (None, "top-right")
        assert page.evaluate(COVERED) == []
        stage, box = page.locator(STAGE).bounding_box(), page.locator(DETAILS).bounding_box()
        assert stage["x"] <= box["x"] and box["x"] + box["width"] <= stage["x"] + stage["width"]
        assert stage["y"] <= box["y"] and box["y"] + box["height"] <= stage["y"] + stage["height"], "inside the map"
        page.evaluate("(id) => %s.getElementById(id).emit('tap')" % CY, ATTIC)
        page.wait_for_timeout(900)
        assert page.evaluate(COVERED) == []
    finally:
        dev_gg.post(POSITIONS, {"reset": True, "locked": False})
        time.sleep(1)


def drag_details(page, dx, dy):
    grip = page.locator("[data-testid=survey-details-grip]").bounding_box()
    x, y = grip["x"] + 20, grip["y"] + 8
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx / 2, y + dy / 2, steps=4)
    page.mouse.move(x + dx, y + dy, steps=4)
    page.mouse.up()
    page.wait_for_timeout(500)


def test_details_can_be_moved_by_hand(webui, page):
    open_map(webui, page, settings=False)
    page.evaluate("(id) => %s.getElementById(id).emit('tap')" % CY, HALL)
    page.wait_for_timeout(800)
    details, stage = page.locator(DETAILS), page.locator(STAGE).bounding_box()
    before = details.bounding_box()
    step = -200 if before["x"] - stage["x"] > 300 else 200  # away from the side they are at
    drag_details(page, step, 60)
    moved = details.bounding_box()
    assert abs(moved["x"] - (before["x"] + step)) <= 2 and abs(moved["y"] - (before["y"] + 60)) <= 2
    assert details.get_attribute("data-place") == "manual"
    assert page.evaluate(CY + ".nodes('.sel').length") == 1, "moving them does not end the selection"

    # the map zoomed: they stay where they were put
    box = page.locator(MAP).bounding_box()
    page.mouse.move(box["x"] + 60, box["y"] + box["height"] - 60)
    page.mouse.wheel(0, -200)
    page.wait_for_timeout(900)
    assert details.bounding_box() == moved and details.get_attribute("data-place") == "manual"

    # never out of the map
    drag_details(page, 3000, 3000)
    far = details.bounding_box()
    assert far["x"] + far["width"] <= stage["x"] + stage["width"] + 1
    assert far["y"] + far["height"] <= stage["y"] + stage["height"] + 1

    # closed and opened again: placed by the page
    page.get_by_role("button", name="Close the details").click()
    page.wait_for_timeout(400)
    page.evaluate("(id) => %s.getElementById(id).emit('tap')" % CY, HALL)
    page.wait_for_timeout(800)
    assert details.get_attribute("data-place") not in (None, "manual")


CUT_OFF = """() => {
  const cy = document.querySelector("[aria-label='Radio map']")._cyreg.cy;
  return cy.nodes().filter(n => { const b = n.renderedBoundingBox({includeLabels: true});
    return b.x1 < 0 || b.y1 < 0 || b.x2 > cy.width() || b.y2 > cy.height(); }).map(n => n.id());
}"""


def test_page_follows_the_window_in_both_directions(webui, page):
    """The map grew with a wider window and then kept that width: the page scrolled sideways."""
    def state():
        page.wait_for_timeout(1200)
        return (page.locator(STAGE).bounding_box()["width"],
                page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth"))

    open_map(webui, page, settings=False)
    try:
        page.set_viewport_size({"width": 1300, "height": 1100})
        narrow, _ = state()
        page.set_viewport_size({"width": 1800, "height": 1100})
        wide, _ = state()
        assert wide > narrow + 100
        page.set_viewport_size({"width": 1300, "height": 1100})
        again, overflow = state()
        assert again == narrow, "the map is as wide as before the window grew"
        assert overflow <= 1, "the page scrolls sideways by %d px" % overflow
        assert page.evaluate(CUT_OFF) == [], "the map shows all of it at the new size"

        # a view somebody chose is left alone
        box = page.locator(MAP).bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.wheel(0, -300)
        page.wait_for_timeout(600)
        zoom = page.evaluate(CY + ".zoom()")
        page.set_viewport_size({"width": 1100, "height": 1100})
        state()
        assert page.evaluate(CY + ".zoom()") == zoom
    finally:
        page.set_viewport_size({"width": 1500, "height": 1100})
        page.wait_for_timeout(800)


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
    stage, box = page.locator(STAGE).bounding_box(), page.locator(DETAILS).bounding_box()
    assert box["y"] >= stage["y"] + stage["height"], "below the matrix, not on it"
    assert page.locator("label", has_text="Lock the arrangement").count() == 0, "the map controls go with the map"
    assert page.get_by_role("button", name="Fit").count() == 0
    assert page.get_by_role("button", name="Back to the rings").count() == 0


# -- what the page makes of a survey (the answer of the gateway is written by the test) --------------

BY_PROBE, BY_FORWARD, BY_PRESENT = 1, 2, 4
SEEN = int(time.time()) - 600


def module(sn, hears=(), **more):
    return dict({"sn": int(sn), "line": LINE_A, "seen": SEEN, "hears": [list(h) for h in hears]}, **more)


def with_survey(webui, page, dev_gg, modules, line_test=False):
    """Open the map with these modules as the survey of the gateway. The rest of the answer is Dev-GG's own."""
    answer = dev_gg.get(SURVEY)
    answer["modules"] = modules
    answer["runs"] = [{"line": LINE_A, "time": SEEN, "modules": 2, "links": 2}] if line_test else []
    page.unroute("**/rest/radio-survey")
    page.route("**/rest/radio-survey", lambda route: route.fulfill(json=answer)
               if route.request.method == "GET" else route.continue_())
    open_map(webui, page)
    page.locator("select[aria-label='Alarm line']").select_option(value=str(LINE_A))
    page.wait_for_timeout(1200)


@pytest.fixture
def own_survey(page):
    yield
    page.unroute("**/rest/radio-survey")


def edge(page):
    """The link between Hall and Attic on the map, None if there is none."""
    return page.evaluate("() => { const e = %s.edges('[kind = \"mm\"]'); return e.length ? e[0].data() : null; }" % CY)


def flagged(page):
    return page.evaluate(CY + ".nodes('[?flag]').map(n => n.data('label'))")


def select(page, node):
    page.evaluate("(id) => %s.getElementById(id).emit('tap')" % CY, node)
    page.wait_for_timeout(500)
    return page.locator(DETAILS).inner_text()


def test_two_smoke_detectors_that_hear_each_other(webui, page, dev_gg, own_survey):
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PROBE)], rssi=-60, rssiTime=SEEN, asked=1),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)], asked=1)], line_test=True)
    link = edge(page)
    assert link and not link["oneWay"] and not link["missing"]
    assert "hear each other" in link["tip"]
    assert flagged(page) == []
    assert "Asked once" in select(page, HALL)
    assert page.locator("[data-testid=survey-not-surveyed]").count() == 0
    assert webui.errors == []


def test_passed_on_packet_tells_one_direction_only(webui, page, dev_gg, own_survey):
    """Hall passed a packet of Attic on: it hears Attic. Nobody asked the other way, and the line was not surveyed."""
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_FORWARD)], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC)])
    link = edge(page)
    assert link and link["oneWay"] and not link["missing"]
    assert "Regression Survey Hall hears Regression Survey Attic" in link["tip"]
    assert "the other direction is not known" in link["tip"] and "not the other way round" not in link["tip"]
    assert "other direction not known" in select(page, HALL)
    assert flagged(page) == [], "one packet says too little to judge a line by"
    assert "Regression Survey House" in page.locator("[data-testid=survey-not-surveyed]").inner_text()


def test_question_without_an_answer_is_one_direction_for_sure(webui, page, dev_gg, own_survey):
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PROBE)], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC)], line_test=True)
    assert "not the other way round" in edge(page)["tip"]
    assert sorted(flagged(page)) == ["Regression Survey Attic", "Regression Survey Hall"], \
        "an alarm is passed on over links in both directions only"


def test_reported_missing_link_is_drawn_and_named(webui, page, dev_gg, own_survey):
    """Radio link supervision: Hall reported Attic as missing, Attic still hears Hall."""
    with_survey(webui, page, dev_gg, [module(HALL, misses=[[int(ATTIC), SEEN]], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)])], line_test=True)
    link = edge(page)
    assert link and link["missing"]
    assert "Regression Survey Hall reported Regression Survey Attic as missing" in link["tip"]
    assert "Regression Survey Attic hears Regression Survey Hall" in link["tip"]
    assert page.evaluate(CY + ".edges('[?missing]')[0].style('line-style')") == "dashed"
    assert "1 reported missing" in page.locator(STATS).inner_text()
    hall = select(page, HALL)
    assert "REPORTED AS MISSING (1)" in hall.upper() and "IS HEARD ONLY BY (1)" in hall.upper()
    assert "REPORTED MISSING BY (1)" in select(page, ATTIC).upper()
    assert sorted(flagged(page)) == ["Regression Survey Attic", "Regression Survey Hall"]

    page.locator("select[aria-label='View']").select_option("matrix")
    page.wait_for_timeout(800)
    cells = page.locator("table.matrix td.missing")
    assert cells.count() == 1 and "reported Regression Survey Attic as missing" in cells.first.get_attribute("title")


def test_link_that_was_only_ever_reported_missing(webui, page, dev_gg, own_survey):
    """Nothing was heard of Attic but the report about it: it is on the map, with the broken link."""
    with_survey(webui, page, dev_gg, [module(HALL, misses=[[int(ATTIC), 0]], rssi=-60, rssiTime=SEEN),
                                      {"sn": int(ATTIC), "seen": 0, "hears": []}])
    link = edge(page)
    assert link and link["missing"] and "time not known" in link["tip"]
    assert "0 links between them" in page.locator(STATS).inner_text()


def test_present_answer_is_a_link(webui, page, dev_gg, own_survey):
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PRESENT)], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC, [(HALL, SEEN, BY_FORWARD | BY_PROBE)])])
    link = edge(page)
    assert link and not link["oneWay"] and "hear each other" in link["tip"]


def test_smoke_detector_that_asked_again_and_again_is_a_weak_spot(webui, page, dev_gg, own_survey):
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PROBE)], rssi=-60, rssiTime=SEEN, asked=2),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)], asked=5)], line_test=True)
    assert flagged(page) == ["Regression Survey Attic"], "asking twice can be a collision, five times is none"
    attic = select(page, ATTIC)
    assert "Weak spot: Asked 5 times who hears it in the last line test" in attic
    assert attic.count("Asked 5 times") == 1, "said once"
    assert "Asked 2 times" in select(page, HALL)


def test_links_do_not_go_old(webui, page, dev_gg, own_survey):
    """A link seen a year ago is a link: a survey does not have to be repeated every few weeks."""
    long_ago = SEEN - 365 * 24 * 3600
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, long_ago, BY_PROBE)], rssi=-60, rssiTime=long_ago),
                                      module(ATTIC, [(HALL, long_ago, BY_PROBE)])], line_test=True)
    link = edge(page)
    assert link and not link["oneWay"] and "old" not in link
    assert page.evaluate(CY + ".edges().filter(e => Number(e.style('opacity')) < 1).length") == 0
    assert flagged(page) == []
    assert page.locator("label", has_text="Old links").count() == 0
    assert "old" not in page.locator(STATS).inner_text()
    page.locator("button[aria-label='About the radio survey']").click()
    page.wait_for_timeout(300)
    assert page.get_by_text("30 days").count() == 0
    page.keyboard.press("Escape")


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
    note = "Select a smoke detector to see what it hears."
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
    phone.evaluate("(id) => %s.getElementById(id).emit('tap')" % CY, HALL)
    phone.wait_for_timeout(500)
    stage, details = phone.locator(STAGE).bounding_box(), phone.locator(DETAILS).bounding_box()
    assert details["y"] >= stage["y"] + stage["height"], "on a phone the details follow the map"
    # an info text opens to the side that has room
    for section, label in ((SETTINGS, "About locking the arrangement"), (LEGEND, "About links reported missing")):
        info(phone, section, label)
        box = phone.locator(INFO_TEXT).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 390, "%s: %r" % (label, box)
        overflow = phone.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1, "%s makes the page scroll sideways by %d px" % (label, overflow)


def test_non_admin_user_does_not_get_the_page(webui, guest):
    """Like the other pages of the Gateway menu it is listed there for everybody and opens for administrators."""
    guest.goto(webui.base + PAGE, wait_until="domcontentloaded")
    guest.wait_for_timeout(2500)
    assert guest.locator(STAGE).count() == 0
    assert not guest.url.endswith(PAGE)
