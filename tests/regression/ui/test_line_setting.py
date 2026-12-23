"""Line setting of alarm lines on the Alarm Lines page: value, colour and tooltip of every case, the
badges of smoke detectors set to another line, the warning before a line action, the edit dialog.

Ten made-up alarm lines with made-up smoke detectors. Nothing is transmitted: every confirmation dialog is
aborted. How a line learns its setting from radio packets is covered by the radio tests.
"""
import time

import pytest

from bench import testdata
from bench.cleanup import remove_test_data
from bench.testdata import (LINE_AUTOMATIC, LINE_BY_HAND, LINE_FROM_PACKET, RM_FM_BASIS_X, RM_FM_PRO, RM_FM_PRO_X,
                            line_code)
from bench.webui import CLICK_IN_ROW, DIALOG

pytestmark = pytest.mark.ui

B = 0x7E57A1B0
NEUTRAL, WARNING, GREY, PRIMARY, SECONDARY = ("badge-neutral", "badge-warning", "text-base-content/40",
                                              "badge-primary", "badge-secondary")
NOT_KNOWN = "Not known from the smoke detectors of this line - A.0 is used"
FROM_DETECTORS = "From the smoke detectors of this line"

LINES = [  # id, name, source, line code
    (B + 1, "Regression: FM Pro X on A.3", LINE_AUTOMATIC, None),
    (B + 2, "Regression: FM Pro X set differently", LINE_AUTOMATIC, None),
    (B + 3, "Regression: FM Basis X only", LINE_AUTOMATIC, None),
    (B + 4, "Regression: no smoke detectors", LINE_AUTOMATIC, None),
    (B + 5, "Regression: set by hand to B.2", LINE_BY_HAND, line_code("B", 2)),
    (B + 6, "Regression: set by hand, detector differs", LINE_BY_HAND, line_code("C", 1)),
    (B + 7, "Regression: taken from a radio packet", LINE_FROM_PACKET, line_code("D", 5)),
    (B + 8, "Regression: old FM Pro on A.1", LINE_AUTOMATIC, None),
    (B + 9, "Regression: rotary position unknown", LINE_AUTOMATIC, None),
    (B + 10, "Regression: collective alarm line H.0", LINE_AUTOMATIC, None),
]

DETECTORS = [  # id, location, line, radio module, rotary position (None: not known), entered by hand
    (900211, "Regression Pro X A.3 one", B + 1, RM_FM_PRO_X, ("A", 3), False),
    (900212, "Regression Pro X A.3 two", B + 1, RM_FM_PRO_X, ("A", 3), False),
    (900213, "Regression Pro X A.1 one", B + 2, RM_FM_PRO_X, ("A", 1), False),
    (900214, "Regression Pro X A.1 two", B + 2, RM_FM_PRO_X, ("A", 1), False),
    (900215, "Regression Pro X A.3 three", B + 2, RM_FM_PRO_X, ("A", 3), False),
    (900216, "Regression Basis X", B + 3, RM_FM_BASIS_X, ("A", 0), False),
    (900217, "Regression Pro X C.4", B + 6, RM_FM_PRO_X, ("C", 4), False),
    (900218, "Regression old FM Pro A.1", B + 8, RM_FM_PRO, ("A", 1), True),
    (900219, "Regression Pro X unknown", B + 9, RM_FM_PRO_X, None, False),
    (900220, "Regression Pro X H.0", B + 10, RM_FM_PRO_X, ("H", 0), False),
]

EXPECTED = {  # line: (value, style, tooltip, number of differing detectors)
    B + 1: ("A.3", NEUTRAL, FROM_DETECTORS, None),
    B + 2: ("A.1", WARNING, "Differs from the line of 1 smoke detector of this alarm line (A.3) - it does not react", "1"),
    B + 3: ("A.0", GREY, "FM Basis X - fixed to A.0", None),
    B + 4: ("A.0", GREY, NOT_KNOWN, None),
    B + 5: ("B.2", PRIMARY, "Set by hand", None),
    B + 6: ("C.1", WARNING, "Differs from the line of 1 smoke detector of this alarm line (C.4) - it does not react", "1"),
    B + 7: ("D.5", SECONDARY, "Taken from a radio packet of this line", None),
    B + 8: ("A.1", NEUTRAL, FROM_DETECTORS, None),
    B + 9: ("A.0", GREY, NOT_KNOWN, None),
    B + 10: ("H.0", NEUTRAL, FROM_DETECTORS, None),
}

# Line setting of every row: the row is found by the alarm line ID shown below the name
READ_CELLS = r"""(testid) => [...document.querySelectorAll('[data-testid=' + testid + ']')].map(el => {
    let row = el; while (row && !/\d{6,}/.test(row.innerText || '')) row = row.parentElement;
    const id = row ? ((row.innerText || '').match(/(\d{6,})/) || [])[1] : null;
    const indicator = el.closest('.indicator');
    return {id: id ? Number(id) : null, label: el.textContent.trim(), cls: el.className,
            tip: (el.closest('[data-tip]') || {getAttribute: () => ''}).getAttribute('data-tip') || '',
            count: indicator ? indicator.querySelector('[data-testid=line-setting-count]').textContent.trim() : null};
})"""

READ_BADGES = r"""() => [...document.querySelectorAll('[data-testid=detector-line-badge]')]
    .filter(e => e.offsetParent).map(el => {
        let row = el; while (row && !/\d{6,}/.test(row.innerText || '')) row = row.parentElement;
        return {id: Number(((row.innerText || '').match(/(\d{6,})/) || [])[1]), text: el.textContent.trim(),
                warn: el.className.includes('badge-warning')};
    })"""


@pytest.fixture(scope="module")
def lines_and_detectors(webui, dev_gg, ha_or_none, register_lines):
    remove_test_data(dev_gg, ha_or_none)
    register_lines(dev_gg.lines() + [testdata.alarm_line(name, line_id, source, code)
                                     for line_id, name, source, code in LINES])
    time.sleep(1)
    for device_id, location, line_id, model, position, manual in DETECTORS:
        if position:
            dev_gg.put_device(testdata.read_out_detector(device_id, location, model, line_id, *position, manual=manual))
        else:
            dev_gg.put_device(testdata.detector(device_id, location, radio_model=model, line_id=line_id))
        time.sleep(0.4)
    time.sleep(3)
    yield
    webui.close()  # no page may reload lists while the test data is deleted
    remove_test_data(dev_gg, ha_or_none, [d[1] for d in DETECTORS])


@pytest.fixture(scope="module")
def page(webui, admin_credentials, lines_and_detectors):
    return webui.sign_in(*admin_credentials, width=1500, height=1300)


def cells(webui, page, testid="line-setting"):
    """line ID -> (value, style, tooltip, count) of the made-up lines."""
    webui.goto(page, "/gateway/alarm-lines", "[data-testid=%s]" % testid, settle=1500)
    return {row["id"]: (row["label"], row["cls"], row["tip"], row["count"])
            for row in page.evaluate(READ_CELLS, testid) if row["id"] in EXPECTED}


def shown(got, lines=EXPECTED):
    """What the page shows, reduced to the style the expectation names."""
    return {line: (got[line][0], next((s for s in (NEUTRAL, WARNING, GREY, PRIMARY, SECONDARY) if s in got[line][1]),
                                      got[line][1]), got[line][2], got[line][3])
            for line in lines if line in got}


def stored(dev_gg, line_id):
    return next(line for line in dev_gg.lines() if line["id"] == line_id)


def open_edit(webui, page, line_id):
    webui.goto(page, "/gateway/alarm-lines", "[data-testid=line-setting]", settle=1000)
    assert page.evaluate(CLICK_IN_ROW, [line_id, "Edit alarm line"])
    page.wait_for_selector("select#AlarmLineSetting", timeout=15000)
    assert page.locator("input#AlarmLineID").input_value() == str(line_id), "the dialog of the right line"


def save_dialog(page):
    page.locator(DIALOG + " button[type=submit]").click()
    time.sleep(2)


def test_every_case_shows_value_colour_and_tooltip(webui, page):
    assert shown(cells(webui, page)) == EXPECTED


def test_collective_alarm_pairing_is_shown(webui, page):
    """H.0 is paired with the lines set to A or B: it names them, and they name it. A line whose setting is not
    known (A.0 assumed) and the lines of other letters show nothing."""
    got = {line: (v[0], v[2]) for line, v in cells(webui, page, "line-pairing").items()}
    paired = {B + 1: "A.3", B + 2: "A.1", B + 3: "A.0", B + 5: "B.2", B + 8: "A.1"}
    name = {line_id: line_name for line_id, line_name, _, _ in LINES}
    assert set(got) == set(paired) | {B + 10}, "only the collective alarm line and the lines paired with it"
    for line in paired:
        assert got[line] == ("H.0", "A collective alarm crosses between this line and %s (H.0)" % name[B + 10])
    label, tip = got[B + 10]
    assert label == "A, B"
    assert tip.startswith("Collective alarm line: a collective alarm crosses between it and the lines set to "
                          "A or B - here: "), tip
    for line, setting in paired.items():
        assert "%s (%s)" % (name[line], setting) in tip
    for line in (B + 4, B + 6, B + 7, B + 9):
        assert name[line] not in tip, "not paired with H.0"


def test_detectors_set_differently_carry_their_line(webui, page):
    webui.goto(page, "/gateway/alarm-lines", "[data-testid=line-setting]", settle=1500)
    badges = page.evaluate(READ_BADGES)

    def on(line):
        return sorted((b["text"], b["warn"]) for b in badges if b["id"] == line)

    assert on(B + 2) == [("A.1", False), ("A.1", False), ("A.3", True)], "the mixed line: A.3 in yellow"
    assert on(B + 6) == [("C.4", True)], "differs from the line set by hand"
    assert [b for b in badges if b["id"] in EXPECTED and b["id"] not in (B + 2, B + 6)] == [], \
        "no badges where every detector is on the line used"


def confirmation(page, line_id, action):
    """Open the confirmation of a line action, read it and abort - nothing is sent."""
    assert page.evaluate(CLICK_IN_ROW, [line_id, action])
    page.wait_for_selector(DIALOG, timeout=10000)
    page.wait_for_timeout(400)
    dialog = page.locator(DIALOG).last
    text = " ".join(dialog.inner_text().split())
    warnings = dialog.locator("[data-testid=line-mismatch-warning]").count()
    dialog.get_by_role("button", name="Abort").click()
    page.wait_for_timeout(500)
    return text, warnings


def test_line_actions_warn_about_detectors_that_will_not_react(webui, page):
    webui.goto(page, "/gateway/alarm-lines", "[data-testid=line-setting]", settle=1500)

    text, warnings = confirmation(page, B + 2, "Start line test")
    assert warnings == 1 and "Regression Pro X A.3 three (A.3)" in text and "will not react" in text

    text, warnings = confirmation(page, B + 6, "Start commissioning")
    assert warnings == 1 and "Regression Pro X C.4 (C.4)" in text

    text, warnings = confirmation(page, B + 1, "Trigger fire alarm")
    assert warnings == 0, "no warning when every detector is on the line used"


def test_edit_dialog_offers_every_line_setting(webui, page):
    open_edit(webui, page, B + 4)
    options = page.locator("select#AlarmLineSetting option").all_inner_texts()
    assert options[0] == "Automatic (A.0, not known from the smoke detectors)"
    assert len(options) == 77, "Automatic and 76 lines: A.0 - G.9, H.0, H.1, H.2, H.4, H.5, H.7"
    assert "G.9" in options and "H.7" in options and "H.3" not in options


def test_setting_by_hand_and_back_to_automatic(webui, page, dev_gg):
    open_edit(webui, page, B + 4)
    page.locator("select#AlarmLineSetting").select_option(label="F.7")
    save_dialog(page)
    line = stored(dev_gg, B + 4)
    assert (line["lineCodeSource"], line["lineCode"]) == (LINE_BY_HAND, line_code("F", 7))
    assert shown(cells(webui, page), [B + 4]) == {B + 4: ("F.7", PRIMARY, "Set by hand", None)}

    open_edit(webui, page, B + 4)
    page.locator("select#AlarmLineSetting").select_option(index=0)
    save_dialog(page)
    line = stored(dev_gg, B + 4)
    assert line["lineCodeSource"] == LINE_AUTOMATIC and "lineCode" not in line


def test_setting_from_a_packet_stays_when_the_line_is_edited(webui, page, dev_gg):
    open_edit(webui, page, B + 7)
    assert "D.5 (from a radio packet)" in page.locator("select#AlarmLineSetting option:checked").inner_text()
    page.locator("input#AlarmLineName").fill("Regression: taken from a radio packet")
    save_dialog(page)
    line = stored(dev_gg, B + 7)
    assert (line["lineCodeSource"], line["lineCode"]) == (LINE_FROM_PACKET, line_code("D", 5))


def test_phone_layout_shows_the_same(webui, admin_credentials, lines_and_detectors):
    phone = webui.sign_in(*admin_credentials, width=390, height=1400)
    some = [B + 1, B + 2, B + 4, B + 6]
    assert shown(cells(webui, phone, "line-setting-mobile"), some) == {line: EXPECTED[line] for line in some}


def test_no_page_errors(webui):
    assert webui.errors == []
