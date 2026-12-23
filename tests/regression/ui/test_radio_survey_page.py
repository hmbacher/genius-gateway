"""The Radio Survey page (Gateway > Radio Survey): map and matrix of the smoke detectors, a smoke detector
dragged to its place, the lock, back to the rings, the buttons above it, the alarm lines below it that choose
what is shown, the legend that names what the map shows and folds away, the guided
discovery ("Find smoke detectors") and what it offers to add, and that the page is for administrators.

Three made-up smoke detectors on two made-up alarm lines. Nothing is transmitted and nothing found is
saved: the state of the discovery and the answers to its requests are written by the test
(`with_discovery`), and the editors it opens are cancelled. The arrangement of the map and the lock of
Dev-GG are put back as they were found; its survey is not cleared. What the page makes of a survey - links
and what they are known from, reports of the radio link supervision, the count of questions, weak spots -
is tested with an answer of the gateway that the test writes itself (`with_survey`); that the gateway
collects it from frames over the air, and runs the discovery, is the part of rf/test_radio_survey_radio.py.
"""
import faulthandler
import os
import re
import time

import pytest

from bench import adoption, testdata
from bench.cleanup import remove_test_data
from bench.simulator import module_of
from bench.webui import DIALOG, dialog_text

pytestmark = pytest.mark.ui

PAGE = "/gateway/radio-survey"
SURVEY = "/rest/radio-survey"
POSITIONS = SURVEY + "/positions"
STAGE, STATS, DETAILS = "[data-testid=survey-stage]", "[data-testid=survey-stats]", "[data-testid=survey-details]"
MAP = "[aria-label='Radio map']"
LEGEND, TOOLBAR = "[data-testid=survey-legend]", "[data-testid=survey-toolbar]"
FOLD = " button.btn-circle.btn-sm"  # folds a section; the info icons in it are smaller buttons
INFO_TEXT = "[role=dialog]"
CY = "document.querySelector(\"[aria-label='Radio map']\")._cyreg.cy"
LINE_A, LINE_B = testdata.TEST_LINE + 0x15, testdata.TEST_LINE + 0x16
DETECTORS = [(900261, "Regression Survey Hall", LINE_A), (900262, "Regression Survey Attic", LINE_A),
             (900263, "Regression Survey Annex", LINE_B)]
HALL, ATTIC, ANNEX = (str(module_of(d[0])) for d in DETECTORS)
NEW_LINE = testdata.TEST_LINE + 0x18  # an alarm line Dev-GG does not have
FOUND = module_of(900268)  # a made-up radio module of no smoke detector


@pytest.fixture(autouse=True)
def no_endless_wait():
    """A call to the page that does not return would wait for ever (page.evaluate has no time limit; it
    happened while the map's elements were returned, see TAP). After five minutes in one test the run says
    where it waits (reports/hang-radio-survey-page.txt: the output of the run is captured) and ends - what it
    made up on Dev-GG is removed by the next run."""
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
def detectors(webui, dev_gg, ha_or_none, register_lines):
    remove_test_data(dev_gg, ha_or_none)
    found = dev_gg.get(SURVEY)
    dev_gg.post(POSITIONS, {"reset": True, "locked": False})  # the rings, whatever Dev-GG had
    register_lines(dev_gg.lines() + [testdata.alarm_line("Regression Survey House", LINE_A),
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


# The page keeps the view, the alarm line and the filters per user in the browser. The tests start from these:
# as a first visit, but with the unknown smoke detectors hidden - Dev-GG hears radio modules by itself, and
# they would be on the map of every test.
AS_BEFORE = {"mode": "map", "filter": {"lines": [], "unknown": False, "links": True, "mark": True}}
KEEP = object()  # open the page with what the browser has
STORE = """(settings) => {
    const name = JSON.parse(localStorage.getItem('user') || '{}').username || '';
    const key = name ? 'gg-radio-survey:' + name : 'gg-radio-survey';
    if (settings === null) localStorage.removeItem(key);
    else localStorage.setItem(key, typeof settings === 'string' ? settings : JSON.stringify(settings));
    return key;
}"""


def open_map(webui, page, settings=AS_BEFORE):
    """Open the map with these kept settings; None is a first visit, KEEP leaves what the browser has."""
    if settings is not KEEP:
        page.evaluate(STORE, settings)
    webui.goto(page, PAGE, STAGE, settle=500)
    page.wait_for_function("() => { const el = document.querySelector(\"[aria-label='Radio map']\");"
                           " return el && el._cyreg && el._cyreg.cy && el._cyreg.cy.nodes().length > 0; }",
                           timeout=30000)
    page.wait_for_timeout(1000)


def tool(page, label):
    """A button on the map."""
    return page.locator(TOOLBAR + " button[aria-label='%s']" % label)


def switch(page, label, on):
    """Switch a button on the map on or off; it is in colour while it is on."""
    button = tool(page, label)
    if (button.get_attribute("aria-pressed") == "true") != on:
        button.click()
        page.wait_for_timeout(800)


# Playwright copies the result of page.evaluate with every object it reaches. A cytoscape element reaches all of
# the graph library, whose caches are arrays indexed by hash values: a few entries, but up to two billion long.
# Copying one kept the page busy for seconds, now and then for good - so the calls on the map return plain
# values only, and a tap returns nothing.
TAP = "(id) => { const cy = %s; (id === null ? cy : cy.getElementById(id)).emit('tap'); }" % CY


def tap(page, node=None):
    """Click a smoke detector of the map (None: the background)."""
    page.evaluate(TAP, node)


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
    assert page.locator(STATS).count() == 0, "no line of numbers under the map"
    assert page.get_by_text("Last line test of").count() == 0, "nor about the last line test above it"
    assert webui.errors == []


BOTH_VIEWS = ["Map", "Matrix", "Unknown detectors"]  # the view and the first filter
TOOLS = BOTH_VIEWS + ["Radio links", "Weak spots", "Fit", "Back to the rings", "Lock the arrangement"]
ICON_ONLY = """els => els.map(e => !!e.querySelector('svg')
    && ![...e.childNodes].some(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim()))"""
# a separator is shown between two buttons of one row only, never at the start or the end of a row: per separator
# whether it is shown and whether the buttons before and after it are in one row
SEPARATORS = """() => {
    const buttons = [...document.querySelectorAll('[data-testid=survey-toolbar] :is(button, select, [data-separator])')];
    const mid = e => e.getBoundingClientRect().top + e.getBoundingClientRect().height / 2;
    return buttons.filter(e => e.dataset.separator !== undefined).map(s => {
        const i = buttons.indexOf(s), before = buttons[i - 1], after = buttons[i + 1];
        return [getComputedStyle(s).visibility === 'visible',
                Math.abs(mid(before) - mid(after)) < 4 && Math.abs(mid(s) - mid(after)) < 4]; }); }"""


# Where the tooltip of a button is ([left, right]), and the frame of the map ([left, right]). The tooltip is drawn
# below the element around the button, in the middle or from one of its sides.
TIP_AT = """b => {
    const t = b.parentElement, tip = getComputedStyle(t, '::before'), r = t.getBoundingClientRect();
    const w = parseFloat(tip.width);
    const left = t.classList.contains('tip-from-start') ? r.left
        : t.classList.contains('tip-from-end') ? r.right - w : r.left + r.width / 2 - w / 2;
    const frame = document.querySelector('[data-testid=survey-stage]').getBoundingClientRect();
    return [left, left + w, [frame.left, frame.right]]; }"""


def toolbar_order(page):
    """The buttons above the drawing, a separator as "|"."""
    return page.locator(TOOLBAR + " :is(button, select, [data-separator])").evaluate_all(
        "els => els.map(e => e.dataset.separator !== undefined ? '|' : e.getAttribute('aria-label'))")


def tip(button):
    """The tooltip of a button on the map: it is on the element around it."""
    return button.locator("xpath=..").get_attribute("data-tip")


def test_buttons_above_the_map_choose_what_it_shows(webui, page):
    """Icons in a row above the drawing, each with a tooltip; one that is on is in colour. Separators divide the
    view, the filters and the handling of the map."""
    open_map(webui, page)
    bar, buttons = page.locator(TOOLBAR), page.locator(TOOLBAR + " button")
    assert buttons.evaluate_all("els => els.map(e => e.getAttribute('aria-label'))") == TOOLS
    assert toolbar_order(page) == ["Map", "Matrix", "|", "Unknown detectors", "Radio links",
                                   "Weak spots", "|", "Fit", "Back to the rings", "Lock the arrangement"]
    assert page.evaluate(SEPARATORS) == [[True, True]] * 2, "one row on a wide screen"
    assert buttons.evaluate_all(ICON_ONLY) == [True] * len(TOOLS), "icons, no words"
    assert all(tip(buttons.nth(i)) for i in range(len(TOOLS)))
    assert page.locator(STAGE + " input").count() == 0, "no switches, nothing folded away"
    assert page.locator("[data-testid=survey-settings]").count() == 0
    box, area = bar.bounding_box(), page.locator(MAP).bounding_box()
    assert abs(box["x"] - area["x"]) <= 1 and abs(box["width"] - area["width"]) <= 1, (box, area)
    assert abs(box["y"] + box["height"] - area["y"]) <= 1, "a row above the drawing, not on it"
    assert box["height"] < 60, "one row on a wide screen"
    clear = page.locator("button[aria-label='Clear the radio survey']")
    assert "btn-error" in clear.get_attribute("class"), "clearing is told apart"

    pressed = buttons.evaluate_all("els => els.map(e => e.getAttribute('aria-pressed'))")
    assert pressed == ["true", "false", "false", "true", "true", None, None, "false"], pressed
    for i, state in enumerate(pressed):
        if state is not None:
            assert ("btn-primary" in buttons.nth(i).get_attribute("class")) == (state == "true"), TOOLS[i]

    weak = tool(page, "Weak spots")
    assert tip(weak) == "Do not mark weak spots"
    switch(page, "Weak spots", False)
    assert tip(weak) == "Mark weak spots" and "btn-primary" not in weak.get_attribute("class")
    switch(page, "Weak spots", True)

    choose_lines(page, LINE_B)
    page.wait_for_timeout(1000)
    assert page.evaluate(CY + ".nodes('[kind = \"own\"]').length") == 1
    assert webui.errors == []


def test_legend_is_below_the_map_and_folds_away(webui, page):
    open_map(webui, page)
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


LINES = "[data-testid=survey-lines]"  # the alarm lines below the drawing: what is shown is chosen there
SIGNS, LEGEND_LINES = LEGEND + " .legend", LINES + " [data-testid=survey-line]"


def legend_labels(page):
    """The signs the legend explains."""
    return [line.strip() for line in page.locator(SIGNS).inner_text().splitlines() if line.strip()]


def legend_lines(page, outline=False):
    """The made-up alarm lines below the drawing: [(id, registered, colour of the bullet, text)], with `outline`
    the outline of each instead. A line of the house that Dev-GG has smoke detectors of its own on is listed
    there as well and is none of the test."""
    found = page.locator(LEGEND_LINES).evaluate_all("""els => els.map(e => [
        Number(e.dataset.line), e.dataset.registered === 'true',
        getComputedStyle(e.querySelector('.bullet')).backgroundColor, e.innerText.replace(/\\s+/g, ' ').trim(),
        getComputedStyle(e.querySelector('button[aria-pressed]')).borderTopStyle])""")
    return [entry[4] if outline else tuple(entry[:4]) for entry in found if testdata.is_test_line(entry[0])]


def own_line_colours(dev_gg):
    """The colour of the alarm line of every smoke detector Dev-GG has of its own, as the browser reports it."""
    colours = {line["id"]: line["color"] for line in dev_gg.lines()}
    return [rgb(colours[d["radioModule"]["lineId"]]) for d in dev_gg.devices()
            if not testdata.is_made_up(d) and (d.get("radioModule") or {}).get("sn")
            and d["radioModule"].get("lineId") in colours]


def chosen_lines(page):
    """The alarm lines chosen below the drawing; none: all of them are shown."""
    return page.locator(LEGEND_LINES + "[data-chosen=true]").evaluate_all("els => els.map(e => Number(e.dataset.line))")


def choose_lines(page, *lines):
    """Show these alarm lines only; none: all of them."""
    for line in set(chosen_lines(page)) ^ set(lines):
        page.locator(LEGEND_LINES + "[data-line='%d'] button[aria-pressed]" % line).click()
    page.wait_for_timeout(1000)
    assert sorted(chosen_lines(page)) == sorted(lines)


def rgb(colour):
    """'#257de0' as the browser reports a colour."""
    return "rgb(%d, %d, %d)" % tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def test_legend_names_only_what_the_map_shows(webui, page, dev_gg, own_survey):
    """Labels are a few words, the rest is behind info icons; what is not on the map is not in the legend."""
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PROBE)], rssi=-60, rssiTime=SEEN, asked=2),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)], rssi=-85, rssiTime=SEEN, asked=5)],
                line_test=True)
    legend = page.locator(LEGEND)
    assert legend_labels(page) == ["Genius Gateway", "Registered detector", "Weak spot",
                                   "Good connection", "Weak connection", "Radio link"]
    # the signal strength behind a quality is a tooltip
    tips = legend.locator("[data-tip]").evaluate_all("els => els.map(e => e.dataset.tip)")
    assert len(tips) == 2 and "-70 dBm or better" in tips[0] and "below -80 dBm" in tips[1], tips
    # no line around a symbol but its own (a class named like one of the style library drew one)
    shadows = legend.locator("img.disc").evaluate_all("els => els.map(e => getComputedStyle(e).boxShadow)")
    assert sum(1 for shadow in shadows if shadow != "none") == 1, shadows  # the weak spot has its amber ring
    assert "falls apart" in info(page, LEGEND, "About weak spots")
    page.keyboard.press("Escape")
    assert page.locator(INFO_TEXT).count() == 0

    switch(page, "Weak spots", False)
    switch(page, "Radio links", False)
    assert legend_labels(page) == ["Genius Gateway", "Registered detector",
                                   "Good connection", "Weak connection"]
    switch(page, "Radio links", True)
    switch(page, "Weak spots", True)

    # an unknown smoke detector, and a link reported missing: that is no radio link any more
    with_survey(webui, page, dev_gg, [module(HALL, misses=[[int(ATTIC), SEEN]], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)]),
                                      module(FOUND, rssi=-75, rssiTime=SEEN)], line_test=True)
    labels = legend_labels(page)
    assert "Unknown detector" not in labels, "hidden unless asked for"
    switch(page, "Unknown detectors", True)
    labels = legend_labels(page)
    assert {"Unknown detector", "Fair connection", "Reported missing"} <= set(labels), labels
    assert "Radio link" not in labels and "Weak connection" not in labels, labels
    assert page.locator(SIGNS).bounding_box()["height"] < 200, "no label takes more than a line on a wide screen"
    assert "not registered" in info(page, LEGEND, "About unknown detectors")
    assert "does not hear" in info(page, LEGEND, "About links reported missing")
    page.keyboard.press("Escape")
    # the ring of an unknown smoke detector is dashed, on the map and in the legend
    assert legend.locator("svg.dashes circle").get_attribute("stroke-dasharray")
    assert "-70 to -80 dBm" in " ".join(legend.locator("[data-tip]").evaluate_all("els => els.map(e => e.dataset.tip)"))


def test_alarm_lines_without_a_line_test_are_named(webui, page):
    open_map(webui, page)
    note = page.locator("[data-testid=survey-not-surveyed]").inner_text()
    assert "Regression Survey House" in note
    assert "Regression Survey Annex" not in note, "a line of one smoke detector has no links to survey"
    assert page.evaluate(CY + ".nodes('[?flag]').filter(n => n.data('label').startsWith('Regression')).length") == 0, \
        "no weak spots claimed for a line that was never surveyed"


def test_one_alarm_line_shows_its_smoke_detectors_only(webui, page):
    open_map(webui, page)
    choose_lines(page, LINE_A)
    page.wait_for_timeout(1200)
    labels = page.evaluate(CY + ".nodes('[kind = \"own\"]').map(n => n.data('label'))")
    assert sorted(labels) == ["Regression Survey Attic", "Regression Survey Hall"]


def test_selecting_a_smoke_detector_shows_its_details(webui, page):
    open_map(webui, page)
    assert page.locator(DETAILS).count() == 0, "nothing selected, nothing in the way"
    tap(page, HALL)
    page.wait_for_timeout(500)
    details = page.locator(DETAILS).inner_text()
    assert "Regression Survey Hall" in details and HALL in details
    assert page.evaluate(CY + ".nodes('.sel').length") == 1
    tap(page)  # a click on the background
    page.wait_for_timeout(400)
    assert page.locator(DETAILS).count() == 0


def overlaps(a, b):
    return (min(a["x"] + a["width"], b["x"] + b["width"]) > max(a["x"], b["x"])
            and min(a["y"] + a["height"], b["y"] + b["height"]) > max(a["y"], b["y"]))


def test_details_float_on_the_map(webui, page):
    open_map(webui, page)
    stage = page.locator(STAGE).bounding_box()
    assert stage["width"] > 950, "the map has the whole width"
    tap(page, HALL)
    page.wait_for_timeout(500)
    box = page.locator(DETAILS).bounding_box()
    assert page.locator(STAGE).bounding_box() == stage, "the map keeps its size"
    assert stage["y"] <= box["y"] and box["y"] + box["height"] <= stage["y"] + stage["height"], "on the map"
    assert stage["x"] <= box["x"] and box["x"] + box["width"] <= stage["x"] + stage["width"]
    assert not overlaps(box, page.locator(TOOLBAR).bounding_box()), "not on the buttons"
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
    lock = tool(page, "Lock the arrangement")
    assert lock.get_attribute("aria-pressed") == "false" and tip(lock) == "Lock the arrangement"
    lock.click()
    page.wait_for_timeout(1000)
    assert dev_gg.get(SURVEY)["locked"] is True
    assert lock.get_attribute("aria-pressed") == "true" and "btn-primary" in lock.get_attribute("class"), \
        "the button shows that dragging is switched off"
    assert tip(lock) == "Unlock the arrangement"
    before = place_of(page, ATTIC)
    drag(page, ATTIC, 80, 50)
    assert place_of(page, ATTIC) == before

    open_map(webui, page)
    assert lock.get_attribute("aria-pressed") == "true", "the lock is the gateway's, not the browser's"
    lock.click()
    page.wait_for_timeout(1000)
    assert dev_gg.get(SURVEY)["locked"] is False
    assert lock.get_attribute("aria-pressed") == "false"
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
        open_map(webui, page)
        tap(page, HALL)
        page.wait_for_timeout(800)
        assert page.locator(DETAILS).get_attribute("data-place") not in (None, "top-right")
        assert page.evaluate(COVERED) == []
        stage, box = page.locator(STAGE).bounding_box(), page.locator(DETAILS).bounding_box()
        assert stage["x"] <= box["x"] and box["x"] + box["width"] <= stage["x"] + stage["width"]
        assert stage["y"] <= box["y"] and box["y"] + box["height"] <= stage["y"] + stage["height"], "inside the map"
        assert not overlaps(box, page.locator(TOOLBAR).bounding_box()), "not on the buttons"
        tap(page, ATTIC)
        page.wait_for_timeout(900)
        assert page.evaluate(COVERED) == []
        assert not overlaps(page.locator(DETAILS).bounding_box(), page.locator(TOOLBAR).bounding_box())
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
    open_map(webui, page)
    tap(page, HALL)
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

    # never out of the map, nor on the buttons above it
    drag_details(page, 3000, 3000)
    far = details.bounding_box()
    assert far["x"] + far["width"] <= stage["x"] + stage["width"] + 1
    assert far["y"] + far["height"] <= stage["y"] + stage["height"] + 1
    drag_details(page, 0, -3000)
    assert details.bounding_box()["y"] >= page.locator(MAP).bounding_box()["y"] - 1, "below the buttons"

    # closed and opened again: placed by the page
    page.get_by_role("button", name="Close the details").click()
    page.wait_for_timeout(400)
    tap(page, HALL)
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

    open_map(webui, page)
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


def show_matrix(page):
    tool(page, "Matrix").click()
    page.wait_for_selector("table.matrix", timeout=5000)
    page.wait_for_timeout(500)


def test_matrix_has_a_row_per_smoke_detector(webui, page):
    open_map(webui, page)
    show_matrix(page)
    assert tool(page, "Matrix").get_attribute("aria-pressed") == "true"
    assert tool(page, "Map").get_attribute("aria-pressed") == "false"
    rows = page.locator("table.matrix tbody tr")
    names = " ".join(rows.all_inner_texts())
    for _, location, _ in DETECTORS:
        assert location in names
    bar, table = page.locator(TOOLBAR).bounding_box(), page.locator("table.matrix").bounding_box()
    assert bar["y"] + bar["height"] <= table["y"], "the buttons above the table, not on it"
    assert toolbar_order(page) == ["Map", "Matrix", "|", "Unknown detectors"], \
        "the filters and the handling of the map go with the map"
    assert page.locator(LEGEND).count() == 0, "the matrix explains itself"
    page.locator("table.matrix tbody tr th button", has_text="Regression Survey Annex").click()
    page.wait_for_timeout(400)
    assert "Regression Survey Annex" in page.locator(DETAILS + " h3").inner_text()
    stage, box = page.locator(STAGE).bounding_box(), page.locator(DETAILS).bounding_box()
    assert box["y"] >= stage["y"] + stage["height"], "below the matrix, not on it"
    tool(page, "Map").click()
    page.wait_for_timeout(1500)
    assert page.locator(MAP).count() == 1 and page.locator(LEGEND).count() == 1


# -- what the page makes of a survey (the answer of the gateway is written by the test) --------------

BY_PROBE, BY_FORWARD, BY_PRESENT = 1, 2, 4
SEEN = int(time.time()) - 600
RADIO_LINK = "Radio link between Regression Survey "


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
    if LINE_A in [entry[0] for entry in legend_lines(page)]:  # offered while it has smoke detectors to show
        choose_lines(page, LINE_A)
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
    tap(page, node)
    page.wait_for_timeout(500)
    return page.locator(DETAILS).inner_text()


def test_two_smoke_detectors_that_hear_each_other(webui, page, dev_gg, own_survey):
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PROBE)], rssi=-60, rssiTime=SEEN, asked=1),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)], asked=1)], line_test=True)
    link = edge(page)
    assert link and not link["missing"]
    assert RADIO_LINK in link["tip"] and "seen" in link["tip"]
    assert flagged(page) == []
    details = select(page, HALL)
    assert "Asked" not in details, "asking once is what every detector does"
    assert "ago" not in details, "links do not go old: their age is in the tooltips only"
    assert page.locator("[data-testid=survey-not-surveyed]").count() == 0
    assert webui.errors == []


def test_passed_on_packet_is_a_radio_link(webui, page, dev_gg, own_survey):
    """Hall passed a packet of Attic on. Radio carries both ways alike: the page does not tell directions apart."""
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_FORWARD)], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC)])
    link = edge(page)
    assert link and not link["missing"] and "oneWay" not in link
    assert RADIO_LINK in link["tip"]
    for word in ("hears", "direction", "other way"):
        assert word not in link["tip"], word
    details = select(page, HALL)
    assert "RADIO LINKS (1)" in details.upper() and "direction" not in details
    assert page.evaluate(CY + ".edges('[kind = \"mm\"]')[0].style('target-arrow-shape')") == "none", "no arrow"
    assert flagged(page) == [], "the line was not surveyed"
    assert "Regression Survey House" in page.locator("[data-testid=survey-not-surveyed]").inner_text()


def test_question_without_an_answer_is_a_radio_link(webui, page, dev_gg, own_survey):
    """Attic did not answer: its answer may just have been lost. The link counts for the weak spots."""
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PROBE)], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC)], line_test=True)
    assert RADIO_LINK in edge(page)["tip"]
    assert flagged(page) == []


def test_reported_missing_link_is_drawn_and_named(webui, page, dev_gg, own_survey):
    """Radio link supervision: Hall reported Attic as missing, Attic still hears Hall."""
    with_survey(webui, page, dev_gg, [module(HALL, misses=[[int(ATTIC), SEEN]], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)])], line_test=True)
    link = edge(page)
    assert link and link["missing"]
    assert "Regression Survey Hall reported Regression Survey Attic as missing" in link["tip"]
    assert "Regression Survey Attic still hears Regression Survey Hall" in link["tip"]
    assert RADIO_LINK not in link["tip"]
    assert page.evaluate(CY + ".edges('[?missing]')[0].style('line-style')") == "dashed"
    hall = select(page, HALL).upper()
    assert "RADIO LINKS (0)" in hall and "REPORTED AS MISSING (1)" in hall, "a link reported missing is none"
    first = page.locator(DETAILS + " [data-testid=survey-details-section]").first
    assert first.is_disabled() and first.get_attribute("aria-expanded") == "false", "nothing to show"
    attic = select(page, ATTIC).upper()
    assert "REPORTED MISSING BY (1)" in attic and "RADIO LINKS (0)" in attic
    assert sorted(flagged(page)) == ["Regression Survey Attic", "Regression Survey Hall"]

    show_matrix(page)
    cells = page.locator("table.matrix td.missing")
    assert cells.count() == 1 and "reported Regression Survey Attic as missing" in cells.first.get_attribute("title")


def test_link_that_was_only_ever_reported_missing(webui, page, dev_gg, own_survey):
    """Nothing was heard of Attic but the report about it: it is on the map, with the broken link."""
    with_survey(webui, page, dev_gg, [module(HALL, misses=[[int(ATTIC), 0]], rssi=-60, rssiTime=SEEN),
                                      {"sn": int(ATTIC), "seen": 0, "hears": []}])
    link = edge(page)
    assert link and link["missing"] and "time not known" in link["tip"]
    assert "hears" not in link["tip"], "a report is no link"


def test_present_answer_is_a_link(webui, page, dev_gg, own_survey):
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PRESENT)], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC, [(HALL, SEEN, BY_FORWARD | BY_PROBE)])])
    link = edge(page)
    assert link and not link["missing"] and RADIO_LINK in link["tip"]


def test_smoke_detector_that_asked_again_and_again_is_a_weak_spot(webui, page, dev_gg, own_survey):
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PROBE)], rssi=-60, rssiTime=SEEN, asked=2),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)], asked=5)], line_test=True)
    assert flagged(page) == ["Regression Survey Attic"], "asking twice can be a collision, five times is none"
    attic = select(page, ATTIC)
    assert "Weak spot: Asked 5 times who hears it in the last line test" in attic
    assert attic.count("Asked 5 times") == 1, "said once"
    assert "Asked" not in select(page, HALL), "twice is no weak spot, and not worth a line"

    # the buttons of the map do not change the matrix: it has every link and marks every weak spot
    tap(page)
    switch(page, "Weak spots", False)
    switch(page, "Radio links", False)
    assert flagged(page) == [] and page.evaluate(CY + ".edges('[kind = \"mm\"]').length") == 0
    show_matrix(page)
    assert page.locator("table.matrix td.yes").count() == 2, "Hall's row and Attic's"
    weak = page.locator("table.matrix th.name", has_text="Regression Survey Attic").locator("span[title^='Asked 5']")
    assert weak.count() == 1
    tool(page, "Map").click()
    page.wait_for_function("() => { const el = document.querySelector(\"[aria-label='Radio map']\");"
                           " return el && el._cyreg && el._cyreg.cy && el._cyreg.cy.nodes().length > 0; }",
                           timeout=10000)
    page.wait_for_timeout(800)
    assert flagged(page) == [], "the map keeps its own choice"


def test_links_do_not_go_old(webui, page, dev_gg, own_survey):
    """A link seen a year ago is a link: a survey does not have to be repeated every few weeks."""
    long_ago = SEEN - 365 * 24 * 3600
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, long_ago, BY_PROBE)], rssi=-60, rssiTime=long_ago),
                                      module(ATTIC, [(HALL, long_ago, BY_PROBE)])], line_test=True)
    link = edge(page)
    assert link and RADIO_LINK in link["tip"] and "old" not in link
    assert page.evaluate(CY + ".edges().filter(e => Number(e.style('opacity')) < 1).length") == 0
    assert flagged(page) == []
    assert page.locator("label", has_text="Old links").count() == 0
    page.locator("button[aria-label='About the radio survey']").click()
    page.wait_for_timeout(300)
    assert page.get_by_text("30 days").count() == 0
    page.keyboard.press("Escape")


def test_gateway_link_takes_the_weaker_direction(webui, page, dev_gg, own_survey):
    """Hall told in its answer to a Signal Probe that it heard the gateway at -75 dBm; the gateway hears it at -60."""
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PROBE)], rssi=-60, rssiTime=SEEN,
                                             gwRssi=-75, gwRssiTime=SEEN),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)], rssi=-62, rssiTime=SEEN)],
                line_test=True)
    hall = page.evaluate("(id) => %s.getElementById('gw-' + id).data()" % CY, HALL)
    assert hall["label"] == "-75" and "fair" in hall["tip"]
    assert "hears Regression Survey Hall at -60 dBm" in hall["tip"] and "hears the gateway at -75 dBm" in hall["tip"]
    attic = page.evaluate("(id) => %s.getElementById('gw-' + id).data()" % CY, ATTIC)
    assert attic["label"] == "-62" and "hears the gateway" not in attic["tip"], "not told: the one direction"
    select(page, HALL)
    # each value at the side that receives it: the gateway's next to the gateway
    gateway_hears = page.locator(DETAILS + " [data-testid=survey-details-gateway-hears]")
    it_hears = page.locator(DETAILS + " [data-testid=survey-details-it-hears]")
    assert gateway_hears.inner_text().startswith("-60 dBm")
    assert gateway_hears.get_attribute("data-tip").startswith("Gateway hears it at -60 dBm (good")
    assert it_hears.inner_text().startswith("-75 dBm")
    assert it_hears.get_attribute("data-tip").startswith("It hears the gateway at -75 dBm (fair")
    order = page.locator(DETAILS + " [data-testid=survey-details-link] > *").evaluate_all(
        "els => els.map(e => e.getAttribute('alt') || e.dataset.testid || e.querySelector('img')?.alt || '')")
    assert order == ["Genius Gateway", "survey-details-gateway-hears", "", "survey-details-it-hears", "Detector"], order


def test_details_offer_to_add_what_is_not_registered(webui, page, dev_gg, own_survey):
    """A radio module of an alarm line Dev-GG does not have: its details offer to add the smoke detector and to
    adopt the alarm line. The line is listed for the adoption, which nothing proves here; no detector is saved."""
    with_survey(webui, page, dev_gg, [module(HALL, rssi=-60, rssiTime=SEEN),
                                      module(FOUND, line=NEW_LINE, rssi=-70, rssiTime=SEEN)])
    choose_lines(page)
    switch(page, "Unknown detectors", True)
    page.wait_for_timeout(500)
    details = select(page, str(FOUND))
    assert details.count("Radio module %d" % FOUND) == 1, "the name is not repeated below it"
    badges = page.locator(DETAILS + " .badge").all_inner_texts()
    assert badges == ["not registered"], badges
    actions = page.locator("[data-testid=survey-details-actions] button")
    assert actions.evaluate_all("els => els.map(e => e.getAttribute('aria-label'))") == [
        "Add detector", "Adopt alarm line", "Remove from the survey"]
    assert "btn-error" in actions.nth(2).get_attribute("class"), "removing is told apart"
    close = page.locator(DETAILS).get_by_role("button", name="Close the details").bounding_box()
    assert actions.nth(2).bounding_box()["y"] > close["y"] + close["height"] - 1, "below the close button"
    assert page.locator(DETAILS).get_by_role("button", name="Edit detector").count() == 0
    try:
        page.locator(DETAILS).get_by_role("button", name="Adopt alarm line").click()
        waiting = page.locator("[data-testid=adopt-dialog][data-phase=waiting]")
        waiting.wait_for(timeout=10000)
        assert adoption.state(dev_gg)["lineId"] == NEW_LINE
        listed = next(line for line in dev_gg.lines() if line["id"] == NEW_LINE)
        assert listed["registered"] is False and listed["name"] == "Line %d" % NEW_LINE
        waiting.get_by_role("button", name="Cancel").click()
        page.locator("[data-testid=adopt-dialog]").wait_for(state="detached")
        adoption.wait_idle(dev_gg)
        page.wait_for_timeout(600)
        page.locator(DETAILS).get_by_role("button", name="Add detector").click()
        page.wait_for_selector("#radioModuleSN")
        assert page.locator("#radioModuleSN").input_value() == str(FOUND)
        page.locator(DIALOG).get_by_role("button", name="Cancel").click()
        page.wait_for_timeout(600)
        assert next(line for line in dev_gg.lines() if line["id"] == NEW_LINE)["registered"] is False
        assert not any((d.get("radioModule") or {}).get("sn") == FOUND for d in dev_gg.devices())
    finally:
        dev_gg.request("POST", adoption.CANCEL)
        adoption.wait_idle(dev_gg)
        dev_gg.set_lines([line for line in dev_gg.lines() if line["id"] != NEW_LINE])

    # a registered one is edited instead
    details = select(page, HALL)
    assert "Radio module %s" % HALL in details and page.locator(DETAILS + " .badge").count() == 0
    actions = page.locator("[data-testid=survey-details-actions] button").evaluate_all(
        "els => els.map(e => e.getAttribute('aria-label'))")
    assert actions == ["Edit detector"], actions
    assert "btn-primary" in page.locator(DETAILS).get_by_role("button", name="Edit detector").get_attribute("class")
    page.locator(DETAILS).get_by_role("button", name="Edit detector").click()
    page.wait_for_selector("#radioModuleSN")
    assert page.locator("#radioModuleSN").input_value() == HALL
    assert page.locator("#location").input_value() == "Regression Survey Hall"
    page.locator(DIALOG).get_by_role("button", name="Cancel").click()
    page.wait_for_timeout(600)


def test_detail_sections_fold_away_and_empty_ones_stay_shut(webui, page, dev_gg, own_survey):
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PROBE)], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)])], line_test=True)
    select(page, HALL)
    sections = page.locator(DETAILS + " [data-testid=survey-details-section]")
    links = sections.nth(0)
    assert links.inner_text().upper().startswith("RADIO LINKS (1)")
    assert links.get_attribute("aria-expanded") == "true" and links.is_enabled()
    assert sections.count() == 1, "nothing reported missing: no section for it"
    assert "Regression Survey Attic" in page.locator(DETAILS).inner_text()
    links.click()
    page.wait_for_timeout(600)
    assert links.get_attribute("aria-expanded") == "false"
    assert "Regression Survey Attic" not in page.locator(DETAILS).inner_text()
    select(page, ATTIC)
    assert sections.nth(0).get_attribute("aria-expanded") == "false", "folded for the next one as well"
    sections.nth(0).click()
    page.wait_for_timeout(600)
    assert "Regression Survey Hall" in page.locator(DETAILS).inner_text()


def test_alarm_lines_to_choose_name_their_smoke_detectors(webui, page):
    """The number tells the alarm lines apart."""
    open_map(webui, page)
    texts = {entry[0]: entry[3] for entry in legend_lines(page)}
    assert texts[LINE_A] == "Regression Survey House 2" and texts[LINE_B] == "Regression Survey Annex 1", texts


def test_map_says_that_only_unknown_smoke_detectors_are_hidden(webui, page, dev_gg, own_survey):
    """An alarm line of unknown smoke detectors only: the map is not just empty."""
    with_survey(webui, page, dev_gg, [module(HALL, rssi=-60, rssiTime=SEEN),
                                      module(FOUND, line=NEW_LINE, rssi=-70, rssiTime=SEEN)])
    # hidden with its smoke detectors, the line is not offered; chosen before, it stays to be seen
    assert NEW_LINE not in [entry[0] for entry in legend_lines(page)]
    switch(page, "Unknown detectors", True)
    choose_lines(page, NEW_LINE)
    switch(page, "Unknown detectors", False)
    page.wait_for_timeout(800)
    assert chosen_lines(page) == [NEW_LINE]
    hint = page.locator("[data-testid=survey-hidden-unknown]")
    assert hint.inner_text().startswith("1 unknown detector is hidden.")
    hint.get_by_role("button", name="Show unknown detectors").click()
    page.wait_for_function("() => { const el = document.querySelector(\"[aria-label='Radio map']\");"
                           " return el && el._cyreg && el._cyreg.cy && el._cyreg.cy.nodes().length > 1; }",
                           timeout=10000)
    assert page.evaluate("(id) => %s.getElementById(id).length" % CY, str(FOUND)) == 1
    assert tool(page, "Unknown detectors").get_attribute("aria-pressed") == "true", "the button follows"
    assert page.locator("[data-testid=survey-hidden-unknown]").count() == 0


COUNT_ON_TOP = """() => {
    const count = document.querySelector('[data-testid=survey-unknown-count]');
    const box = count.getBoundingClientRect();
    const at = document.elementFromPoint(box.right - 1, box.top + box.height * 0.6);
    return at === count ? '' : (at.getAttribute('aria-label') || at.tagName);
}"""


def test_count_of_unknown_smoke_detectors_is_not_covered(webui, page, dev_gg, own_survey):
    """The count reaches over the edge of its button: the button next to it must not cover it."""
    with_survey(webui, page, dev_gg, [module(HALL, rssi=-60, rssiTime=SEEN),
                                      module(FOUND, line=NEW_LINE, rssi=-70, rssiTime=SEEN)])
    assert page.locator("[data-testid=survey-unknown-count]").inner_text() == "1"
    assert tool(page, "Radio links").is_visible(), "the button next to the count is there"
    assert page.evaluate(COUNT_ON_TOP) == "", "the right edge of the count is covered"


# -- what the page keeps in the browser ---------------------------------------------------------------

def pressed(page, *labels):
    return [tool(page, label).get_attribute("aria-pressed") == "true" for label in labels]


def answer_survey(page, dev_gg, modules):
    answer = dev_gg.get(SURVEY)
    answer["modules"], answer["runs"] = modules, []
    page.unroute("**/rest/radio-survey")
    page.route("**/rest/radio-survey", lambda route: route.fulfill(json=answer)
               if route.request.method == "GET" else route.continue_())


def test_first_visit_shows_the_unknown_smoke_detectors(webui, page, dev_gg, own_survey):
    """Nobody notices radio modules that are not registered while they are hidden: they are shown unless the
    user hid them."""
    answer_survey(page, dev_gg, [module(HALL, rssi=-60, rssiTime=SEEN), module(FOUND, rssi=-70, rssiTime=SEEN)])
    open_map(webui, page, settings=None)
    assert pressed(page, "Map", "Matrix", "Unknown detectors", "Radio links", "Weak spots") == \
        [True, False, True, True, True]
    assert chosen_lines(page) == []
    assert page.evaluate("(id) => %s.getElementById(id).length" % CY, str(FOUND)) == 1, "on the map without a click"
    assert page.locator("[data-testid=survey-hidden-unknown]").count() == 0


def test_view_alarm_line_and_filters_are_kept_per_user(webui, page, dev_gg, own_survey):
    """What the user chose is there at the next visit, in this browser and for this user."""
    answer_survey(page, dev_gg, [module(HALL, rssi=-60, rssiTime=SEEN), module(FOUND, rssi=-70, rssiTime=SEEN)])
    open_map(webui, page, settings=None)
    switch(page, "Unknown detectors", False)
    switch(page, "Radio links", False)
    switch(page, "Weak spots", False)
    choose_lines(page, LINE_A)
    page.wait_for_timeout(500)
    show_matrix(page)

    webui.goto(page, PAGE, "table.matrix", settle=1500)
    assert pressed(page, "Map", "Matrix", "Unknown detectors") == [False, True, False]
    assert chosen_lines(page) == [LINE_A]
    tool(page, "Map").click()
    page.wait_for_selector(MAP, timeout=10000)
    page.wait_for_timeout(800)
    assert pressed(page, "Radio links", "Weak spots") == [False, False]

    # kept under the name of the user: another user of this browser starts with a first visit of his own
    keys = page.evaluate("() => Object.keys(localStorage).filter(k => k.startsWith('gg-radio-survey'))")
    assert len(keys) == 1 and keys[0].startswith("gg-radio-survey:") and len(keys[0]) > len("gg-radio-survey:"), keys
    page.evaluate("(key) => localStorage.setItem('gg-radio-survey:somebody-else', localStorage.getItem(key))", keys[0])
    open_map(webui, page, settings=None)
    assert pressed(page, "Map", "Unknown detectors", "Radio links", "Weak spots") == [True, True, True, True]
    assert chosen_lines(page) == []
    page.evaluate("() => localStorage.removeItem('gg-radio-survey:somebody-else')")


def test_height_of_the_drawing_is_changed_by_its_grip_and_kept(webui, page, dev_gg, own_survey):
    """The grip in the middle of the drawing's lower edge is dragged for another height - nothing but the
    height. The height is there at the next visit; a double-click gives the usual one back."""
    answer_survey(page, dev_gg, [module(HALL, rssi=-60, rssiTime=SEEN)])
    open_map(webui, page)
    area = page.locator(".map-area")
    corner = page.locator("[data-testid=survey-height]")
    usual = area.bounding_box()
    grip = corner.bounding_box()
    assert abs(grip["x"] + grip["width"] / 2 - usual["x"] - usual["width"] / 2) < 1.5, "in the middle"
    assert abs(grip["y"] + grip["height"] / 2 - usual["y"] - usual["height"]) < 1.5, "on the lower edge"
    assert grip["width"] < 80, "the grip only, not the whole edge"
    assert corner.evaluate("e => getComputedStyle(e).cursor") == "ns-resize"
    beside = page.evaluate("([x, y]) => document.elementFromPoint(x, y).closest('[data-testid=survey-height]') === null",
                           [usual["x"] + usual["width"] / 4, usual["y"] + usual["height"]])
    assert beside, "the edge beside the grip does not react"
    x, y = grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 150, y + 120, steps=6)  # sideways as well: the width stays
    page.mouse.up()
    page.wait_for_timeout(500)
    higher = area.bounding_box()
    assert abs(higher["height"] - usual["height"] - 120) < 2 and abs(higher["width"] - usual["width"]) < 1
    kept = page.evaluate("() => Object.keys(localStorage).filter(k => k.startsWith('gg-radio-survey'))"
                         ".map(k => JSON.parse(localStorage.getItem(k)).height)")
    assert kept == [round(higher["height"])]

    open_map(webui, page, settings=KEEP)
    assert abs(area.bounding_box()["height"] - higher["height"]) < 1, "kept for the next visit"
    show_matrix(page)
    assert abs(area.bounding_box()["height"] - higher["height"]) < 1, "the matrix has the same height"
    tool(page, "Map").click()
    page.wait_for_selector(MAP, timeout=10000)

    corner.focus()
    page.keyboard.press("ArrowUp")
    page.wait_for_timeout(300)
    assert abs(area.bounding_box()["height"] - higher["height"] + 20) < 1, "by the keyboard too"
    grip = corner.bounding_box()
    page.mouse.move(grip["x"] + grip["width"] / 2, grip["y"] + grip["height"] / 2)
    page.mouse.down()
    page.mouse.move(grip["x"] + grip["width"] / 2, grip["y"] - 3000, steps=6)
    page.mouse.up()
    page.wait_for_timeout(300)
    assert area.bounding_box()["height"] == 240, "never lower than 240 px"

    corner.dblclick()
    page.wait_for_timeout(500)
    assert abs(area.bounding_box()["height"] - usual["height"]) < 1, "the usual height again"
    open_map(webui, page, settings=KEEP)
    assert abs(area.bounding_box()["height"] - usual["height"]) < 1


@pytest.mark.parametrize("kept", [
    {"mode": "map", "filter": {"line": NEW_LINE + 1, "unknown": False, "links": False, "mark": True}},
    "no settings at all",
    {"mode": "sideways", "filter": {"line": "none", "unknown": "yes", "links": 1}},
], ids=["alarm line that is gone", "not readable", "values of no kind"])
def test_kept_settings_that_do_not_fit_are_not_used(webui, page, dev_gg, own_survey, kept):
    answer_survey(page, dev_gg, [module(HALL, rssi=-60, rssiTime=SEEN)])
    open_map(webui, page, settings=kept)
    assert chosen_lines(page) == [], "an alarm line the gateway does not have is not chosen"
    assert pressed(page, "Map", "Weak spots") == [True, True]
    rest = isinstance(kept, dict) and kept["filter"]["unknown"] is False
    assert pressed(page, "Unknown detectors", "Radio links") == ([False, False] if rest else [True, True]), \
        "what fits is used, the rest is as at a first visit"


# -- the discovery (its state and the answers to its requests come from the test: nothing is sent) ---

FIND = "button[aria-label='Find smoke detectors']"
BAR, BAR_TEXT = "[data-testid=discovery-bar]", "[data-testid=discovery-bar-text]"
START, CHOICE, RESULT = ("[data-testid=discovery-start]", "[data-testid=discovery-choice]",
                         "[data-testid=discovery-result]")
FOREIGN = module_of(900267)  # one of another installation
NEIGHBOURS = [module_of(900265), module_of(900266)]  # two of an alarm line Dev-GG does not have
DISCOVERY_ROUTE = "**/rest/radio-survey/discovery**"


def discovery(step, **more):
    return dict({"id": 41, "step": step, "withProbe": True, "startedAt": int(time.time()) - 120, "current": -1,
                 "responders": [], "lines": []}, **more)


def line_state(line, step, **more):
    return dict({"line": line, "code": 3, "registered": True, "step": step, "started": step != "waiting",
                 "endSent": step not in ("waiting", "running"), "modules": 0, "others": 0, "links": 0}, **more)


def with_discovery(webui, page, dev_gg, state, modules=None, reply=None):
    """Open the map with this state of the discovery. Its requests are recorded and answered by the test."""
    answer = dev_gg.get(SURVEY)
    answer["discovery"] = state
    if modules is not None:
        answer["modules"] = modules
    sent = []

    def requested(route):
        sent.append((route.request.url.split("/rest/radio-survey/discovery", 1)[1], route.request.post_data_json))
        if reply:
            reply(route)
        else:
            route.fulfill(json={"success": True, "id": state["id"] + 1})

    page.unroute("**/rest/radio-survey")
    page.unroute(DISCOVERY_ROUTE)
    page.route("**/rest/radio-survey", lambda route: route.fulfill(json=answer)
               if route.request.method == "GET" else route.continue_())
    page.route(DISCOVERY_ROUTE, requested)
    open_map(webui, page)
    page.wait_for_timeout(500)
    return answer, sent


@pytest.fixture
def own_discovery(page):
    yield
    page.unroute(DISCOVERY_ROUTE)
    page.unroute("**/rest/radio-survey")
    page.unroute("**/rest/alarm-lines")


def test_find_smoke_detectors_starts_nothing_before_it_is_confirmed(webui, page, dev_gg, own_discovery):
    _, sent = with_discovery(webui, page, dev_gg, {"id": 41, "step": "idle"})
    assert page.locator(BAR).count() == 0, "no discovery: no bar"
    page.locator(FIND).click()
    page.wait_for_selector(START)
    text = page.locator(START).inner_text()
    assert "Signal Probe" in text and "You choose" in text and "line test" in text
    stages = page.locator(START + " [data-stage]")
    assert stages.evaluate_all("els => els.map(e => e.dataset.stage)") == ["silent", "choice", "audible"]
    assert "STAGE 1" in stages.nth(0).inner_text().upper() and "STAGE 2" in stages.nth(2).inner_text().upper()
    assert page.locator("[data-testid=discovery-start-no-lines]").count() == 0, "Dev-GG has alarm lines"
    page.locator(START).get_by_role("button", name="Cancel").click()
    page.wait_for_timeout(500)
    assert sent == []


def test_start_without_registered_alarm_lines_says_what_to_do(webui, page, dev_gg, own_discovery):
    """Lines the gateway only lists do not count: it tests its own."""
    lines = dev_gg.get("/rest/alarm-lines")
    lines["lines"] = [dict(line, registered=False) for line in lines["lines"]]
    page.route("**/rest/alarm-lines", lambda route: route.fulfill(json=lines)
               if route.request.method == "GET" else route.continue_())
    with_discovery(webui, page, dev_gg, {"id": 41, "step": "idle"})
    page.locator(FIND).click()
    page.wait_for_selector(START)
    hint = page.locator("[data-testid=discovery-start-no-lines]")
    text = " ".join(hint.inner_text().split())
    assert "No alarm line is registered yet, so no line test is run" in text
    assert "adopt your alarm line from its result" in text and "read out one of your detectors" in text
    assert hint.get_by_role("button", name="Smoke Detectors").is_visible()
    assert page.locator(START).get_by_role("button", name="Start").is_enabled(), "a hint, no bar"
    page.locator(START).get_by_role("button", name="Cancel").click()


def test_start_sends_an_empty_request_and_shows_a_refusal(webui, page, dev_gg, own_discovery):
    _, sent = with_discovery(webui, page, dev_gg, {"id": 41, "step": "idle"},
                             reply=lambda route: route.fulfill(status=409, json={
                                 "success": False, "reason": "A Signal Probe is running."}))
    page.locator(FIND).click()
    page.locator(START).get_by_role("button", name="Start").click()
    page.wait_for_selector("[data-testid=discovery-start-refused]")
    assert sent == [("", {})]
    assert "A Signal Probe is running." in page.locator("[data-testid=discovery-start-refused]").inner_text()
    assert page.locator(START).is_visible(), "the dialog stays open"
    page.locator(START).get_by_role("button", name="Cancel").click()


def test_progress_bar_follows_the_steps(webui, page, dev_gg, own_discovery):
    responders = [{"sn": int(HALL), "line": LINE_A, "code": 3, "rssi": -61, "known": True},
                  {"sn": FOUND, "line": LINE_A, "code": 3, "rssi": -70, "known": False},
                  {"sn": FOREIGN, "line": NEW_LINE, "code": 0x24, "rssi": -80, "known": False}]
    _, sent = with_discovery(webui, page, dev_gg, discovery("probe", elapsedMs=20000, stepMs=60000,
                                                            responders=responders))
    text = page.locator(BAR_TEXT).inner_text()
    assert "Signal Probe" in text and "3 radio modules answered" in text
    assert page.locator(BAR + " progress").count() == 1
    assert page.locator(FIND).is_disabled(), "one discovery at a time"
    page.locator("[data-testid=discovery-cancel]").click()
    page.wait_for_timeout(500)
    assert sent == [("/cancel", None)]

    with_discovery(webui, page, dev_gg, discovery(
        "lines", elapsedMs=30000, stepMs=90000, current=0, responders=responders,
        lines=[line_state(LINE_A, "running", modules=2, others=1, links=2, testLeftMs=860000),
               line_state(LINE_B, "waiting")]))
    text = page.locator(BAR_TEXT).inner_text()
    assert 'Line test 1 of 2: "Regression Survey House"' in text
    assert "2 detectors of the line" in text and "1 of other installations" in text

    with_discovery(webui, page, dev_gg, discovery(
        "alarm-wait", elapsedMs=1000, stepMs=800000, current=1, responders=responders,
        lines=[line_state(LINE_A, "done"), line_state(LINE_B, "alarm", started=True, endSent=False)]))
    assert "A detector is alarming" in page.locator(BAR_TEXT).inner_text()
    assert page.locator("[data-testid=discovery-cancel]").count() == 0, "the end follows the alarm by itself"


def test_choice_takes_the_registered_alarm_lines_and_leaves_the_others_out(webui, page, dev_gg, own_discovery):
    responders = [{"sn": int(HALL), "line": LINE_A, "code": 3, "rssi": -61, "known": True},
                  {"sn": FOUND, "line": LINE_A, "code": 3, "rssi": -70, "known": False},
                  {"sn": NEIGHBOURS[0], "line": NEW_LINE, "code": 0x24, "rssi": -58, "known": False},
                  {"sn": NEIGHBOURS[1], "line": NEW_LINE, "code": 0x24, "rssi": -80, "known": False}]
    _, sent = with_discovery(webui, page, dev_gg, discovery("choose", elapsedMs=15000, stepMs=600000,
                                                            responders=responders))
    page.wait_for_selector(CHOICE, timeout=5000)  # it opens by itself
    row = lambda line: page.locator("%s li[data-line='%d']" % (CHOICE, line))  # noqa: E731
    assert row(LINE_A).locator("input").is_checked() and row(LINE_B).locator("input").is_checked()
    assert row(NEW_LINE).locator("input").count() == 0, "a line that is not registered cannot be chosen"
    assert "1 of 2 detectors answered" in row(LINE_A).inner_text()
    assert "1 not registered" in row(LINE_A).inner_text() and "-61 dBm" in row(LINE_A).inner_text()
    new = row(NEW_LINE).inner_text()
    assert "2 radio modules answered" in new and "C.4" in new and "-58 dBm" in new and "not registered" in new
    note = row(NEW_LINE).locator("[data-testid=discovery-choice-not-registered]").inner_text()
    assert "Not tested" in note and "adopt it from the result" in note
    assert row(LINE_A).locator("[data-testid=discovery-choice-not-registered]").count() == 0
    summary = page.locator("[data-testid=discovery-choice-summary]").inner_text()
    assert "line tests" in summary and "Choose within 9:" in summary
    page.locator(CHOICE).get_by_role("button", name="Start line tests").click()
    page.wait_for_timeout(600)
    assert len(sent) == 1 and sent[0][0] == "/lines"
    chosen = sent[0][1]["lines"]
    assert {LINE_A, LINE_B} <= set(chosen) and NEW_LINE not in chosen
    assert page.locator(CHOICE).count() == 0


def test_result_names_what_each_line_test_found(webui, page, dev_gg, own_discovery):
    modules = [module(HALL, rssi=-60, rssiTime=SEEN), module(ATTIC),
               module(FOUND, rssi=-70, rssiTime=SEEN), module(FOREIGN, line=NEW_LINE)]
    state = discovery("done", responders=[], lines=[line_state(LINE_A, "done", modules=2, others=1, links=2,
                                                               heard=[int(HALL), FOUND, FOREIGN])])
    with_discovery(webui, page, dev_gg, state, modules=modules)
    assert "The discovery is done." in page.locator(BAR_TEXT).inner_text()
    assert page.locator(RESULT).count() == 0, "it was not seen running here: it does not open by itself"
    page.locator(BAR).get_by_role("button", name="Show result").click()
    page.wait_for_selector(RESULT)
    text = page.locator("[data-testid=discovery-result-line]").inner_text()
    assert "Regression Survey House" in text and "Done" in text
    assert "2 detectors of the line answered" in text and "1 radio module of other installations" in text
    assert "Not heard: Regression Survey Attic" in text
    found = page.locator("[data-testid=discovery-result-found]")
    assert str(FOUND) in found.inner_text() and "-70 dBm" in found.inner_text()
    assert str(FOREIGN) not in found.inner_text(), "another installation's module is not offered"
    found.get_by_role("button", name="Add").click()
    page.wait_for_selector("#radioModuleSN")
    assert page.locator("#radioModuleSN").input_value() == str(FOUND)
    page.locator(DIALOG).get_by_role("button", name="Cancel").click()
    page.wait_for_selector(RESULT)  # back to the result
    assert not any((d.get("radioModule") or {}).get("sn") == FOUND for d in dev_gg.devices())
    page.locator(RESULT).get_by_role("button", name="Close").click()


def test_result_opens_by_itself_when_the_discovery_ends_here(webui, page, dev_gg, own_discovery):
    answer, _ = with_discovery(webui, page, dev_gg, discovery(
        "lines", elapsedMs=85000, stepMs=90000, current=0,
        lines=[line_state(LINE_A, "running", modules=2, testLeftMs=800000)]))
    answer["discovery"] = discovery("done", lines=[line_state(LINE_A, "done", modules=2, heard=[int(HALL)])])
    page.wait_for_selector(RESULT, timeout=12000)  # the page reads the survey every 5 s while it runs
    page.locator(RESULT).get_by_role("button", name="Close").click()
    page.wait_for_timeout(400)
    assert page.locator(BAR).get_by_role("button", name="Show result").is_visible(), "the result stays"


def test_line_test_that_was_not_ended_can_be_ended(webui, page, dev_gg, own_discovery):
    """The gateway restarted during a line test: the bar says so and offers to end it."""
    _, sent = with_discovery(webui, page, dev_gg, discovery(
        "interrupted", current=0, lines=[line_state(LINE_B, "running", endSent=False, testLeftMs=600000)]))
    text = page.locator(BAR_TEXT).inner_text()
    assert "restarted during a line test" in text and '"Regression Survey Annex" was not ended' in text
    page.locator(BAR).get_by_role("button", name="End the test now").click()
    page.wait_for_timeout(500)
    assert sent == [("/end-test", {"lineId": LINE_B})]
    page.locator(BAR).get_by_role("button", name="Show result").click()
    page.wait_for_selector("[data-testid=discovery-result-open]")
    assert page.locator(RESULT).get_by_role("button", name="End the test now").is_visible()
    page.locator(RESULT).get_by_role("button", name="Close").click()


# -- alarm lines: a colour per line, the list in the legend ------------------------------------------------

ADOPT_DIALOG = "[data-testid=adopt-dialog]"
NODE_LOOK = """(id) => { const n = %s.getElementById(id);
    const ring = n.style('border-color').replace(/\\s/g, '').replace(/,/g, ', ');  // as the browser writes it
    return [n.data('color') || null, ring, n.style('border-style')]; }""" % CY


def line_of(dev_gg, line_id):
    return next((line for line in dev_gg.lines() if line["id"] == line_id), None)


@pytest.fixture
def heard_line(dev_gg, page):
    """NEW_LINE as the gateway lists a line it heard: not registered, with a colour and the line setting C.4."""
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Line %d" % NEW_LINE, NEW_LINE,
                                                           source=testdata.LINE_FROM_PACKET, code=0x24)])
    listed = line_of(dev_gg, NEW_LINE)
    assert listed["registered"] is False
    yield listed
    page.keyboard.press("Escape")
    dev_gg.request("POST", adoption.CANCEL)
    adoption.wait_idle(dev_gg)
    dev_gg.set_lines([line for line in dev_gg.lines() if line["id"] != NEW_LINE])


def survey_of_three_lines(webui, page, dev_gg):
    with_survey(webui, page, dev_gg, [module(HALL, [(ATTIC, SEEN, BY_PROBE)], rssi=-60, rssiTime=SEEN),
                                      module(ATTIC, [(HALL, SEEN, BY_PROBE)], rssi=-72, rssiTime=SEEN),
                                      module(ANNEX, line=LINE_B, rssi=-66, rssiTime=SEEN),
                                      module(FOUND, line=NEW_LINE, rssi=-75, rssiTime=SEEN)])
    choose_lines(page)
    page.wait_for_timeout(1200)


def test_smoke_detectors_are_drawn_in_the_colour_of_their_alarm_line(webui, page, dev_gg, own_survey, heard_line):
    """Who belongs together is a colour - the ring tells registered from not registered: solid or dashed."""
    house, annex = line_of(dev_gg, LINE_A)["color"], line_of(dev_gg, LINE_B)["color"]
    assert len({house, annex, heard_line["color"]}) == 3, "the gateway proposes a colour of its own for every line"
    survey_of_three_lines(webui, page, dev_gg)
    switch(page, "Unknown detectors", True)
    look = lambda node: page.evaluate(NODE_LOOK, str(node))  # noqa: E731
    assert look(HALL) == [house, rgb(house), "solid"] and look(ATTIC) == [house, rgb(house), "solid"]
    assert look(ANNEX) == [annex, rgb(annex), "solid"]
    assert look(FOUND) == [heard_line["color"], rgb(heard_line["color"]), "dashed"]
    # the same in the dark design: a line keeps its colour
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(800)
    try:
        assert look(HALL)[1] == rgb(house) and look(FOUND)[1] == rgb(heard_line["color"])
    finally:
        page.emulate_media(color_scheme="light")
        page.wait_for_timeout(500)

    # the matrix marks every row with the colour of its line
    show_matrix(page)
    dots = page.locator("[data-testid=matrix-line-colour]").evaluate_all(
        "els => els.map(e => getComputedStyle(e).backgroundColor)")
    assert sorted(dots) == sorted([rgb(house), rgb(house), rgb(annex), rgb(heard_line["color"])]
                                  + own_line_colours(dev_gg)), dots


def test_alarm_lines_are_listed_below_the_drawing(webui, page, dev_gg, own_survey, heard_line):
    """In the frame of the map, below the drawing: the registered lines, after them the ones that are not, with a
    dashed outline - a bullet in the colour of the line, its name and the number of its smoke detectors. A click
    on a line shows the chosen lines only; with none chosen all are shown."""
    house, annex = line_of(dev_gg, LINE_A)["color"], line_of(dev_gg, LINE_B)["color"]
    survey_of_three_lines(webui, page, dev_gg)
    assert legend_lines(page) == [(LINE_A, True, rgb(house), "Regression Survey House 2"),
                                  (LINE_B, True, rgb(annex), "Regression Survey Annex 1")], "the unknown are hidden"
    switch(page, "Unknown detectors", True)
    assert legend_lines(page) == [(LINE_A, True, rgb(house), "Regression Survey House 2"),
                                  (LINE_B, True, rgb(annex), "Regression Survey Annex 1"),
                                  (NEW_LINE, False, rgb(heard_line["color"]), "Line %d (C.4) 1" % NEW_LINE)]
    lists = page.locator(LINES)
    # one list without headings: a line that is not registered is told by its dashed outline
    assert "Alarm lines" not in lists.inner_text() and "Not registered" not in lists.inner_text()
    outlines = legend_lines(page, outline=True)
    assert outlines == ["solid", "solid", "dashed"], outlines
    box, area, stage = lists.bounding_box(), page.locator(MAP).bounding_box(), page.locator(STAGE).bounding_box()
    assert box["y"] >= area["y"] + area["height"] - 1, "below the drawing"
    assert box["y"] + box["height"] <= stage["y"] + stage["height"] + 1, "in its frame"
    assert page.locator(LEGEND + " [data-testid=survey-line]").count() == 0, "not in the legend"
    assert "Alarm lines" not in page.locator(LEGEND).inner_text()
    assert page.locator("select[aria-label='Alarm line']").count() == 0, "the buttons are the choice"
    # no symbol of a smoke detector in the list: a bullet only
    assert page.locator(LEGEND_LINES + " img").count() == 0

    def on_map(*nodes):
        return [page.evaluate("(id) => %s.getElementById(id).length" % CY, str(node)) == 1 for node in nodes]

    show_all = page.locator("[data-testid=survey-lines-all]")
    assert chosen_lines(page) == [] and show_all.is_disabled(), "nothing chosen: all alarm lines"
    assert on_map(HALL, ANNEX, FOUND) == [True, True, True]
    choose_lines(page, LINE_A)
    assert on_map(HALL, ANNEX, FOUND) == [True, False, False]
    assert len(legend_lines(page)) == 3, "the other lines stay to be chosen"
    choose_lines(page, LINE_A, NEW_LINE)
    assert on_map(HALL, ANNEX, FOUND) == [True, False, True], "the lines chosen, one or the other"
    show_all.click()
    page.wait_for_timeout(1000)
    assert chosen_lines(page) == [] and on_map(HALL, ANNEX, FOUND) == [True, True, True]
    # the matrix has the alarm lines and the choice as well
    show_matrix(page)
    assert len(legend_lines(page)) == 3
    choose_lines(page, LINE_B)
    assert page.locator("table.matrix tbody tr").count() == 1
    choose_lines(page)


def test_registered_alarm_line_is_edited_from_below_the_drawing(webui, page, dev_gg, own_survey, heard_line):
    """The pencil opens the dialog of the Alarm Lines page; a new colour is on the map at once."""
    before = line_of(dev_gg, LINE_A)["color"]
    survey_of_three_lines(webui, page, dev_gg)
    try:
        page.locator(LINES).get_by_role("button", name="Edit alarm line Regression Survey House").click()
        dialog = page.locator(DIALOG)
        dialog.wait_for()
        assert dialog.locator("#AlarmLineID").input_value() == str(LINE_A)
        assert dialog.locator("#AlarmLineID").is_disabled()
        dialog.locator("[data-testid=color-text]").fill("#c2410c")
        dialog.get_by_role("button", name="Save").click()
        dialog.wait_for(state="detached")
        page.wait_for_timeout(2000)
        assert line_of(dev_gg, LINE_A)["color"] == "#c2410c"
        assert legend_lines(page)[0] == (LINE_A, True, rgb("#c2410c"), "Regression Survey House 2")
        assert page.evaluate(NODE_LOOK, HALL)[:2] == ["#c2410c", rgb("#c2410c")]
        assert page.evaluate(NODE_LOOK, ANNEX)[0] == line_of(dev_gg, LINE_B)["color"], "the other line keeps its own"
    finally:
        page.keyboard.press("Escape")
        lines = dev_gg.lines()
        for entry in lines:
            if entry["id"] == LINE_A:
                entry["color"] = before
        dev_gg.set_lines(lines)
    assert line_of(dev_gg, LINE_A)["color"] == before


def test_alarm_line_that_is_not_registered_is_adopted_from_below_the_drawing(webui, page, dev_gg, own_survey, heard_line):
    """Adopt opens the adoption; nothing proves it here, so closing the dialog ends it and the line stays."""
    survey_of_three_lines(webui, page, dev_gg)
    switch(page, "Unknown detectors", True)
    page.locator(LINES).get_by_role("button", name="Adopt alarm line Line %d" % NEW_LINE).click()
    waiting = page.locator(ADOPT_DIALOG + "[data-phase=waiting]")
    waiting.wait_for(timeout=10000)
    assert "Line %d" % NEW_LINE in waiting.inner_text()
    assert adoption.state(dev_gg)["lineId"] == NEW_LINE
    assert re.match(r"^(5:00|4:\d\d)$", page.locator("[data-testid=adopt-countdown]").inner_text().strip())
    waiting.get_by_role("button", name="Cancel").click()
    page.locator(ADOPT_DIALOG).wait_for(state="detached")
    adoption.wait_idle(dev_gg)
    assert line_of(dev_gg, NEW_LINE)["registered"] is False
    assert (NEW_LINE, False) in [entry[:2] for entry in legend_lines(page)], "still listed as not registered"
    # the details of one of its radio modules offer the same
    select(page, str(FOUND))
    labels = page.locator("[data-testid=survey-details-actions] button").evaluate_all(
        "els => els.map(e => e.getAttribute('aria-label'))")
    assert labels == ["Add detector", "Adopt alarm line", "Remove from the survey"], labels


def test_result_offers_to_adopt_the_alarm_lines_that_were_not_tested(webui, page, dev_gg, own_discovery,
                                                                       heard_line):
    """Radio modules of a line that is not registered answered the Signal Probe: the result names the line and
    offers its adoption."""
    responders = [{"sn": int(HALL), "line": LINE_A, "code": 3, "rssi": -61, "known": True},
                  {"sn": NEIGHBOURS[0], "line": NEW_LINE, "code": 0x24, "rssi": -58, "known": False},
                  {"sn": NEIGHBOURS[1], "line": NEW_LINE, "code": 0x24, "rssi": -80, "known": False}]
    state = discovery("done", responders=responders,
                      lines=[line_state(LINE_A, "done", modules=1, links=0, heard=[int(HALL)])])
    with_discovery(webui, page, dev_gg, state)
    page.locator(BAR).get_by_role("button", name="Show result").click()
    page.wait_for_selector(RESULT)
    others = page.locator("[data-testid=discovery-result-others]")
    text = " ".join(others.inner_text().split())
    assert "Alarm lines that are not registered" in text and "They were not tested" in text
    row = others.locator("li[data-line='%d']" % NEW_LINE)
    assert others.locator("li").count() == 1, "the registered lines are not among them"
    line_text = " ".join(row.inner_text().split())
    assert "Line %d" % NEW_LINE in line_text and "2 radio modules answered" in line_text
    assert "line setting C.4" in line_text and "strongest -58 dBm" in line_text
    row.get_by_role("button", name="Adopt").click()
    waiting = page.locator(ADOPT_DIALOG + "[data-phase=waiting]")
    waiting.wait_for(timeout=10000)
    assert adoption.state(dev_gg)["lineId"] == NEW_LINE
    waiting.get_by_role("button", name="Cancel").click()
    page.locator(ADOPT_DIALOG).wait_for(state="detached")
    adoption.wait_idle(dev_gg)
    page.wait_for_selector(RESULT)  # back to the result
    assert line_of(dev_gg, NEW_LINE)["registered"] is False
    page.locator(RESULT).get_by_role("button", name="Close").click()


def test_explanation_is_behind_the_info_icon(webui, page):
    open_map(webui, page)
    note = "Select a detector for details, drag it to move it."
    assert page.get_by_text(note).count() == 0
    page.locator("button[aria-label='About the radio survey']").click()
    assert page.get_by_text(note).is_visible()
    popover = page.get_by_text(note).locator("xpath=..")
    assert len(popover.inner_text()) < 160, "short: the explanation is in the docs"
    page.keyboard.press("Escape")


def test_page_fits_a_phone(webui, admin_credentials, dev_gg, detectors):
    phone = webui.sign_in(*admin_credentials, width=390, height=844)
    # a link reported missing and a weak spot: the legend has its info icons
    with_survey(webui, phone, dev_gg, [module(HALL, misses=[[int(ATTIC), SEEN]], rssi=-60, rssiTime=SEEN),
                                       module(ATTIC, [(HALL, SEEN, BY_PROBE)])], line_test=True)
    phone.wait_for_timeout(5000)  # the notification about the connection is gone
    overflow = phone.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 1, "the page scrolls sideways by %d px" % overflow
    box = phone.locator(MAP).bounding_box()
    assert box["width"] > 250 and box["height"] > 300
    bar = phone.locator(TOOLBAR).bounding_box()
    assert bar["x"] >= box["x"] and bar["x"] + bar["width"] <= box["x"] + box["width"] + 1, "the buttons wrap"
    assert bar["height"] < box["height"] / 3, "and leave the map room"
    separators = phone.evaluate(SEPARATORS)
    assert all(shown == one_row for shown, one_row in separators), "none at the start or end of a row: %r" % separators
    # the tooltip of a button at a side of the frame opens away from it: the frame cuts off what is outside
    buttons = phone.locator(TOOLBAR + " button")
    for i in range(buttons.count()):
        buttons.nth(i).hover(force=True)
        phone.wait_for_timeout(300)
        left, right, frame = buttons.nth(i).evaluate(TIP_AT)
        assert frame[0] - 0.5 <= left and right <= frame[1] + 0.5, \
            "the tooltip of %s is cut off" % buttons.nth(i).get_attribute("aria-label")
    phone.mouse.move(5, 5)
    tap(phone, HALL)
    phone.wait_for_timeout(500)
    stage, details = phone.locator(STAGE).bounding_box(), phone.locator(DETAILS).bounding_box()
    assert details["y"] >= stage["y"] + stage["height"], "on a phone the details follow the map"
    # an info text opens to the side that has room
    for section, label in ((LEGEND, "About weak spots"), (LEGEND, "About links reported missing")):
        info(phone, section, label)
        box = phone.locator(INFO_TEXT).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 390, "%s: %r" % (label, box)
        overflow = phone.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1, "%s makes the page scroll sideways by %d px" % (label, overflow)


def test_alarm_lines_below_the_drawing_fit_a_phone(webui, admin_credentials, dev_gg, detectors, heard_line):
    """Three alarm lines, one of them not registered: bullets, names and Adopt stay on the screen."""
    phone = webui.sign_in(*admin_credentials, width=390, height=844)
    with_survey(webui, phone, dev_gg, [module(HALL, rssi=-60, rssiTime=SEEN), module(ATTIC),
                                       module(ANNEX, line=LINE_B),
                                       module(FOUND, line=NEW_LINE, code=0x24, rssi=-75, rssiTime=SEEN)])
    choose_lines(phone)
    switch(phone, "Unknown detectors", True)
    phone.wait_for_timeout(5000)  # the notification about the connection is gone
    overflow = phone.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 1, "the page scrolls sideways by %d px" % overflow
    assert [(entry[0], entry[1]) for entry in legend_lines(phone)] == [(LINE_A, True), (LINE_B, True),
                                                                       (NEW_LINE, False)]
    entries = phone.locator(LEGEND_LINES)
    for i in range(entries.count()):
        box = entries.nth(i).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 390, "alarm line %d below the drawing: %r" % (i, box)
    for name in ("Edit alarm line Regression Survey House", "Adopt alarm line Line %d" % NEW_LINE):
        button = phone.locator(LINES).get_by_role("button", name=name)
        box = button.bounding_box()
        assert button.is_visible() and box["x"] >= 0 and box["x"] + box["width"] <= 390, "%s: %r" % (name, box)


def test_non_admin_user_does_not_get_the_page(webui, guest):
    """Like the other pages of the Gateway menu it is listed there for everybody and opens for administrators."""
    guest.goto(webui.base + PAGE, wait_until="domcontentloaded")
    guest.wait_for_timeout(2500)
    assert guest.locator(STAGE).count() == 0
    assert not guest.url.endswith(PAGE)
