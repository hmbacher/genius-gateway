"""A smoke detector with an old FM Basis radio module in the web interface.

Old modules do not tell their alarm line in an acoustic readout: the gateway takes it from their radio
packets, and their rotary position is entered by hand. One made-up detector, nothing is transmitted - the
learned alarm line is set over REST, standing for one taken from a packet.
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


def old_module_detector(line_id=0):
    return testdata.detector(DEVICE_ID, NAME, radio_model=testdata.RM_FM_BASIS, line_id=line_id)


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
    assert "The alarm line ID is taken over from the next radio packet" in text
    assert "Line ID" not in text, "no line ID row yet"


def test_list_marks_the_detector(webui, admin, detector):
    webui.goto(admin, "/gateway/smoke-detectors", "button[aria-label='Show activity log']", settle=1500)
    tips = admin.evaluate("() => [...document.querySelectorAll('[data-tip]')].map(e => e.getAttribute('data-tip'))")
    assert "FM Basis / FM Pro modules do not answer the range test" in tips
    assert "Line required" in admin.locator("body").inner_text(), "rotary position not entered yet"


def test_details_show_a_learned_line_and_its_source(webui, admin, dev_gg, detector):
    dev_gg.put_device(old_module_detector(line_id=testdata.TEST_LINE))
    time.sleep(1)
    text = details(webui, admin)
    assert "The alarm line ID was taken from a radio packet of the module" in text
    assert str(testdata.TEST_LINE) in text


def test_entering_the_rotary_position_keeps_the_learned_line(webui, admin, dev_gg, detector):
    webui.goto(admin, "/gateway/smoke-detectors", "button[aria-label='Edit smoke detector']", settle=1500)
    assert admin.evaluate(CLICK_EDIT, NAME) < 99, "edit button of the detector found"
    admin.wait_for_selector(DIALOG + " select#lineMinor", timeout=15000)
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
