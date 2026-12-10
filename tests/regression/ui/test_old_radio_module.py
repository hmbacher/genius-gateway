"""A smoke detector with an old FM Basis radio module in the web interface.

Old modules do not tell their alarm line in an acoustic readout: the gateway takes it and their rotary position
from their radio packets; the rotary position can also be entered by hand - it need not be: the editor starts
with "not known" and stores nothing nobody chose. One made-up detector, nothing is transmitted - a learned
alarm line or rotary position is set over REST, standing for one taken from a packet.
"""
import time

import pytest

from bench import testdata
from bench.cleanup import remove_test_data
from bench.webui import CARDS, DIALOG, dialog_text

pytestmark = pytest.mark.ui

DEVICE_ID = 900201
NAME = "Regression Old Module"

# Click the edit button that belongs to the detector with this location (both layout variants are in the page)
CLICK_EDIT = """(name) => {
    let best = null, bestDepth = 99;
    for (const b of document.querySelectorAll("button[aria-label='Edit smoke detector']")) {
        if (!b.offsetParent) continue;
        let e = b, depth = 0;
        while (e && !(e.innerText || '').includes(name)) { e = e.parentElement; depth++; }
        if (e && depth < bestDepth) { best = b; bestDepth = depth; }
    }
    if (best) best.click();
    return bestDepth;
}"""


def old_module_detector(line_id=0, rotary=None, manual=False):
    device = testdata.detector(DEVICE_ID, NAME, radio_model=testdata.RM_FM_BASIS, line_id=line_id)
    if rotary:
        device["radioModule"].update({"lineCharacter": rotary[0], "lineNumber": rotary[1]})
    if manual:
        device["radioModule"]["lineManual"] = True
    return device


@pytest.fixture(scope="module")
def detector(webui, dev_gg, ha_or_none):
    dev_gg.put_device(old_module_detector())
    time.sleep(3)
    yield
    webui.close()  # no page may reload lists while the test data is deleted
    remove_test_data(dev_gg, ha_or_none, [NAME])


def details(webui, page):
    webui.goto(page, "/", CARDS, settle=1000)
    page.locator(CARDS, has_text=NAME).first.click()
    page.wait_for_selector(DIALOG, timeout=15000)
    page.wait_for_timeout(600)
    return dialog_text(page)


def test_details_say_the_line_comes_with_the_next_packet(webui, admin, detector):
    text = details(webui, admin)
    assert "takes the alarm line ID and the rotary position from the radio packets" in text
    assert "What is still missing comes with the next such packet" in text
    assert "Line ID" not in text, "no line ID row yet"


def test_list_marks_the_detector(webui, admin, detector):
    webui.goto(admin, "/gateway/smoke-detectors", "button[aria-label='Show activity log']", settle=1500)
    tips = admin.evaluate("() => [...document.querySelectorAll('[data-tip]')].map(e => e.getAttribute('data-tip'))")
    assert "FM Basis / FM Pro modules do not answer the range test" in tips
    assert "Line not known" in admin.locator("body").inner_text(), "rotary position not entered yet"


def test_details_show_a_learned_line_and_its_source(webui, admin, dev_gg, detector):
    dev_gg.put_device(old_module_detector(line_id=testdata.TEST_LINE))
    time.sleep(1)
    text = details(webui, admin)
    assert str(testdata.TEST_LINE) in text
    assert "What is still missing comes with the next such packet" in text, "the rotary position is still missing"


def test_details_show_a_rotary_position_from_a_packet(webui, admin, dev_gg, detector):
    dev_gg.put_device(old_module_detector(line_id=testdata.TEST_LINE, rotary=("A", 1)))
    time.sleep(1)
    text = details(webui, admin)
    assert "Rotary Switches" in text and "A.1" in text
    assert "What is still missing" not in text
    assert "entered by hand" not in text


def test_details_name_a_rotary_position_entered_by_hand(webui, admin, dev_gg, detector):
    dev_gg.put_device(old_module_detector(line_id=testdata.TEST_LINE, rotary=("A", 1), manual=True))
    time.sleep(1)
    text = details(webui, admin)
    assert "The rotary position was entered by hand" in text


def test_saving_unchanged_keeps_a_rotary_position_from_a_packet(webui, admin, dev_gg, detector):
    dev_gg.put_device(old_module_detector(line_id=testdata.TEST_LINE, rotary=("A", 1)))
    time.sleep(1)
    webui.goto(admin, "/gateway/smoke-detectors", "button[aria-label='Edit smoke detector']", settle=1500)
    assert admin.evaluate(CLICK_EDIT, NAME) < 99, "edit button of the detector found"
    admin.wait_for_selector(DIALOG + " select#lineMinor", timeout=15000)
    assert "taken from a radio packet of this module" in dialog_text(admin)
    admin.locator(DIALOG + " button[type=submit]").click()
    time.sleep(3)

    radio = dev_gg.device(DEVICE_ID)["radioModule"]
    assert (radio["lineCharacter"], radio["lineNumber"]) == ("A", 1)
    assert not radio.get("lineManual"), "still the position the module told"
    # back to a detector without a rotary position for the next test
    dev_gg.put_device(old_module_detector(line_id=testdata.TEST_LINE))
    time.sleep(1)


def test_changing_a_rotary_position_from_a_packet_counts_as_entered_by_hand(webui, admin, dev_gg, detector):
    dev_gg.put_device(old_module_detector(line_id=testdata.TEST_LINE, rotary=("A", 1)))
    time.sleep(1)
    webui.goto(admin, "/gateway/smoke-detectors", "button[aria-label='Edit smoke detector']", settle=1500)
    assert admin.evaluate(CLICK_EDIT, NAME) < 99, "edit button of the detector found"
    admin.wait_for_selector(DIALOG + " select#lineMinor", timeout=15000)
    admin.locator(DIALOG + " select#lineMinor").select_option("2")
    admin.locator(DIALOG + " button[type=submit]").click()
    time.sleep(3)

    radio = dev_gg.device(DEVICE_ID)["radioModule"]
    assert (radio["lineCharacter"], radio["lineNumber"]) == ("A", 2)
    assert radio["lineManual"], "a position changed in the dialog is one entered by hand"
    dev_gg.put_device(old_module_detector(line_id=testdata.TEST_LINE))
    time.sleep(1)


def test_editor_presets_no_rotary_position_and_saving_stores_none(webui, admin, dev_gg, detector):
    """A position nobody chose must not be stored - least of all as entered by hand."""
    webui.goto(admin, "/gateway/smoke-detectors", "button[aria-label='Edit smoke detector']", settle=1500)
    assert admin.evaluate(CLICK_EDIT, NAME) < 99, "edit button of the detector found"
    admin.wait_for_selector(DIALOG + " select#lineMajor", timeout=15000)
    major, minor = admin.locator(DIALOG + " select#lineMajor"), admin.locator(DIALOG + " select#lineMinor")
    assert major.input_value() == "" and major.locator("option:checked").inner_text() == "Not known"
    assert minor.is_disabled(), "no digit without a letter"
    assert "or leave it open" in dialog_text(admin)
    admin.locator(DIALOG + " button[type=submit]").click()
    time.sleep(3)

    radio = dev_gg.device(DEVICE_ID)["radioModule"]
    assert not radio.get("lineCharacter") and not radio.get("lineManual")
    assert radio["lineId"] == testdata.TEST_LINE, "the alarm line ID is kept"
    # the rotary position is not asked for after saving; the alarm line of the detector is not registered
    # on Dev-GG, which the page offers to do - as for every other detector
    admin.wait_for_timeout(1000)
    asked = [dialog_text(admin)] if admin.locator(DIALOG).count() else []
    assert not [text for text in asked if "Set alarm line" in text or "Rotary" in text], asked
    if asked:
        assert asked[0].startswith("Unknown Alarm Line detected")
        admin.locator(DIALOG).get_by_role("button", name="Skip", exact=True).click()


def test_rotary_position_entered_by_hand_can_be_taken_back(webui, admin, dev_gg, detector):
    dev_gg.put_device(old_module_detector(line_id=testdata.TEST_LINE, rotary=("B", 4), manual=True))
    time.sleep(1)
    webui.goto(admin, "/gateway/smoke-detectors", "button[aria-label='Edit smoke detector']", settle=1500)
    assert admin.evaluate(CLICK_EDIT, NAME) < 99, "edit button of the detector found"
    admin.wait_for_selector(DIALOG + " select#lineMajor", timeout=15000)
    assert admin.locator(DIALOG + " select#lineMajor").input_value() == "B"
    assert admin.locator(DIALOG + " select#lineMinor").input_value() == "4"
    admin.locator(DIALOG + " select#lineMajor").select_option("")
    admin.locator(DIALOG + " button[type=submit]").click()
    time.sleep(3)

    radio = dev_gg.device(DEVICE_ID)["radioModule"]
    assert not radio.get("lineCharacter") and not radio.get("lineManual")
    dev_gg.put_device(old_module_detector(line_id=testdata.TEST_LINE))
    time.sleep(1)


def test_entering_the_rotary_position_keeps_the_learned_line(webui, admin, dev_gg, detector):
    webui.goto(admin, "/gateway/smoke-detectors", "button[aria-label='Edit smoke detector']", settle=1500)
    assert admin.evaluate(CLICK_EDIT, NAME) < 99, "edit button of the detector found"
    admin.wait_for_selector(DIALOG + " select#lineMinor", timeout=15000)
    admin.locator(DIALOG + " select#lineMajor").select_option("A")
    admin.locator(DIALOG + " select#lineMinor").select_option("1")
    admin.locator(DIALOG + " button[type=submit]").click()
    time.sleep(3)

    radio = dev_gg.device(DEVICE_ID)["radioModule"]
    assert radio["lineId"] == testdata.TEST_LINE, "the alarm line ID is kept"
    assert (radio["lineCharacter"], radio["lineNumber"]) == ("A", 1)
    assert radio["lineManual"]


def test_other_pages_still_load(webui, admin, detector):
    webui.goto(admin, "/gateway/packet-visualizer", "body", settle=3000)
    assert "Packet" in admin.locator("body").inner_text()
    webui.goto(admin, "/gateway/alarm-lines", "body")
    assert "Detectors" in admin.locator("body").inner_text()


def test_no_page_errors(webui):
    assert webui.errors == []
