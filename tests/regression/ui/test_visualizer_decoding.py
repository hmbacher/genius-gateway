"""The Packet Visualizer decodes what it receives: the packet type, the smoke detector and the flags of a
status change, sender and alarm line by name, and the radio module a supervision report names.

Frames of two made-up smoke detectors on a made-up alarm line, sent by the simulator. Other packets that
reach the visualizer meanwhile are left aside: only packets naming the made-up detectors are looked at.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.cleanup import remove_test_data
from bench.testdata import RM_FM_PRO_X

pytestmark = [pytest.mark.ui, pytest.mark.rf]

A, B = 900264, 900265
LOCATIONS = {A: "Regression Viz Kitchen", B: "Regression Viz Hall"}
LINE = testdata.TEST_LINE + 2
LINE_NAME = "Regression Visualizer Line"
LOGGER, VISUALIZER = "/rest/wslogger", "/rest/packet-visualizer"
PACKET = "div.genius-packet"


@pytest.fixture(scope="module")
def visualizer(webui, admin, dev_gg, simulator, ha_or_none):
    found_logger, found_viz = dev_gg.get(LOGGER), dev_gg.get(VISUALIZER)
    dev_gg.post(LOGGER, dict(found_logger, wsLoggerEnabled=True))
    dev_gg.post(VISUALIZER, dict(found_viz, showDetails=True, showMetadata=True))
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line(LINE_NAME, LINE)])
    for device_id in (A, B):
        dev_gg.put_device(testdata.detector(device_id, LOCATIONS[device_id], RM_FM_PRO_X, LINE))
        time.sleep(1)
    time.sleep(2)
    webui.goto(admin, "/gateway/packet-visualizer", "text=Waiting for packets")
    yield admin
    simulator.send(sim.status_change(A, cleared_mask=0x3F, line=LINE), "Regression visualizer: all clear", settle=2)
    webui.close()
    dev_gg.post(VISUALIZER, found_viz)
    dev_gg.post(LOGGER, found_logger)
    remove_test_data(dev_gg, ha_or_none, list(LOCATIONS.values()))


class Shown:
    """A packet as the visualizer shows it: its whole text (the folded-away bytes too) and its element."""

    def __init__(self, text, element):
        self.text, self.element = text, element

    def __contains__(self, part):
        return part in self.text

    def chips(self, kind):
        return [" ".join(t.split()) for t in self.element.locator(".chip-status-" + kind).all_text_contents()]


def _packets(page):
    """{packet number: text} of every packet shown."""
    shown = {}
    for text in page.locator(PACKET).all_text_contents():
        text = " ".join((text or "").split())
        if text.startswith("#"):
            shown[text.split(" ", 1)[0]] = text
    return shown


def received(page, simulator, frame, title, needle, timeout=15):
    """Send a frame and return the packet that came in since, holding `needle`."""
    before = set(_packets(page))
    simulator.send(frame, title, settle=1)
    end = time.time() + timeout
    while time.time() < end:
        new = [(number, text) for number, text in _packets(page).items() if number not in before and needle in text]
        if new:
            number, text = new[-1]
            return Shown(text, page.locator(PACKET).filter(has_text=number + " "))
        time.sleep(0.3)
    return None


def test_status_change_names_detector_flags_sender_and_line(visualizer, simulator):
    text = received(visualizer, simulator, sim.status_change(A, set_mask=sim.BATTERY_LOW, line=LINE),
                    "Regression visualizer: battery low", LOCATIONS[A])
    assert text is not None, "the packet is shown"
    assert "Status Change" in text and "36 B" in text
    assert text.chips("set") == ["Battery low"] and text.chips("cleared") == []
    assert LINE_NAME in text
    assert text.text.count(LOCATIONS[A]) >= 2, "the detector and its radio module as sender"


def test_cleared_flag_is_shown(visualizer, simulator):
    text = received(visualizer, simulator, sim.status_change(A, cleared_mask=sim.BATTERY_LOW, line=LINE),
                    "Regression visualizer: battery ok", LOCATIONS[A])
    assert text is not None and "Status Change" in text
    assert text.chips("set") == [] and text.chips("cleared") == ["Battery low"]


def test_alarm_start_and_stop(visualizer, simulator):
    text = received(visualizer, simulator, sim.status_change(A, set_mask=sim.ALARM, line=LINE),
                    "Regression visualizer: alarm", LOCATIONS[A])
    assert text is not None and "Start Alarm" in text
    text = received(visualizer, simulator, sim.status_change(A, cleared_mask=sim.ALARM, line=LINE),
                    "Regression visualizer: alarm end", LOCATIONS[A])
    assert text is not None and "Stop Alarm" in text


def test_forwarded_status_change_names_the_forwarding_module(visualizer, simulator):
    text = received(visualizer, simulator,
                    sim.status_change(A, set_mask=sim.DEVICE_FAULT, line=LINE, sender=sim.module_of(B)),
                    "Regression visualizer: forwarded", LOCATIONS[B])
    assert text is not None and "Status Change" in text and text.chips("set") == ["Device fault"]
    assert LOCATIONS[A] in text and LOCATIONS[B] in text, "origin and forwarding module"
    simulator.send(sim.status_change(A, cleared_mask=sim.DEVICE_FAULT, line=LINE), "Regression visualizer: ok",
                   settle=1)


def test_supervision_series(visualizer, simulator):
    text = received(visualizer, simulator, sim.supervision_series(sim.module_of(A), line=LINE),
                    "Regression visualizer: supervision series", LOCATIONS[A])
    assert text is not None and "Supervision Series" in text and "28 B" in text and LINE_NAME in text


def test_module_missing_and_present_name_the_module(visualizer, simulator):
    text = received(visualizer, simulator, sim.module_missing(sim.module_of(A), sim.module_of(B), line=LINE),
                    "Regression visualizer: module missing", LOCATIONS[B])
    assert text is not None and "Module Missing" in text
    assert LOCATIONS[A] in text and LOCATIONS[B] in text, "the reporting and the missing module"
    text = received(visualizer, simulator, sim.module_present(sim.module_of(A), sim.module_of(B), line=LINE),
                    "Regression visualizer: module present", "Module Present")
    assert text is not None and LOCATIONS[A] in text and LOCATIONS[B] in text


def test_mount_event_is_named(visualizer, simulator):
    text = received(visualizer, simulator, sim.mount_event(A, sim.MOUNT_DISMOUNTED, line=LINE),
                    "Regression visualizer: taken off its base", "Taken Off Base")
    assert text is not None and "29 B" in text and "Off base" in text and LINE_NAME in text
    text = received(visualizer, simulator, sim.mount_event(A, sim.MOUNT_MOUNTED, line=LINE),
                    "Regression visualizer: put back", "Put Back on Base")
    assert text is not None and "On base" in text
    text = received(visualizer, simulator, sim.mount_event(A, sim.MOUNT_REMOVED, line=LINE),
                    "Regression visualizer: removed", "Detector Removed")
    assert text is not None and "Removed" in text


def test_copies_of_a_frame_are_shown_once(visualizer, simulator):
    """A module sends a frame many times. The visualizer shows the frame once and counts its copies (in detail,
    without the radio: test_visualizer_copies.py). A detector the gateway does not know, so the frame changes
    nothing there - after a change the gateway misses copies (rf/test_reception_after_a_change.py)."""
    before = set(_packets(visualizer))
    simulator.send(sim.status_change(900263, cleared_mask=sim.DEVICE_FAULT, line=LINE), "Regression visualizer: copies",
                   repeat=6, settle=4)
    new = [number for number, text in _packets(visualizer).items() if number not in before and "Status Change" in text]
    assert len(new) == 1, "one packet for all copies"
    chips = visualizer.locator(PACKET).filter(has_text=new[0] + " ").first.locator(".meta-data").all_text_contents()
    counter = next(int(c.strip()[:-1]) for c in chips if c.strip().endswith("×"))
    assert 2 <= counter <= 6, counter


def test_no_page_errors(webui):
    assert webui.errors == []
