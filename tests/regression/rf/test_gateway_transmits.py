"""The gateway sends line tests for the line setting of the alarm line - the line its radio modules are set to.

Dev-GG itself transmits here: line test start and stop, on made-up alarm lines only, and every start is
followed by a stop. Fire alarm and commissioning are never sent. What was sent is read from the serial log
of Dev-GG ("Action ... is sent for the line setting X.Y.").
"""
import time

import pytest

from bench import testdata
from bench.cleanup import remove_test_data
from bench.testdata import LINE_AUTOMATIC, LINE_BY_HAND, LINE_FROM_PACKET, RM_FM_PRO_X, line_code

ACTIONS = "/rest/alarm-lines/do"
ALLOWED = ("line-test-start", "line-test-stop")
BASE = testdata.TEST_LINE + 0x0A

FROM_DETECTORS, BY_HAND, FROM_PACKET, NOT_KNOWN = BASE, BASE + 1, BASE + 2, BASE + 3
LINES = [  # line, name, source, line code, the line setting it is sent for
    (FROM_DETECTORS, "Regression TX: FM Pro X on A.3", LINE_AUTOMATIC, None, "A.3"),
    (BY_HAND, "Regression TX: set by hand to B.2", LINE_BY_HAND, line_code("B", 2), "B.2"),
    (FROM_PACKET, "Regression TX: from a packet, C.6", LINE_FROM_PACKET, line_code("C", 6), "C.6"),
    (NOT_KNOWN, "Regression TX: not known", LINE_AUTOMATIC, None, "A.0"),
]
DETECTORS = [(900231, "Regression TX Pro X one"), (900232, "Regression TX Pro X two")]


@pytest.fixture(scope="module")
def lines(dev_gg, ha_or_none, serial_log):
    if not serial_log.available:
        pytest.skip("what the gateway sends is read from its serial log (DEV_GG_SERIAL_PORT)")
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line(name, line_id, source, code)
                                       for line_id, name, source, code, _ in LINES])
    time.sleep(1)
    for device_id, location in DETECTORS:
        dev_gg.put_device(testdata.read_out_detector(device_id, location, RM_FM_PRO_X, FROM_DETECTORS, "A", 3))
        time.sleep(1)
    time.sleep(3)
    yield
    remove_test_data(dev_gg, ha_or_none, [location for _, location in DETECTORS])


def transmit(dev_gg, serial_log, line_id, action, timeout=60):
    """Have Dev-GG send a line test action - made-up lines and line test start / stop only - and wait until
    the transmission finished. Returns the lines it logged for it."""
    assert testdata.is_test_line(line_id), "the gateway only transmits for made-up alarm lines"
    assert action in ALLOWED, "the gateway only sends line test start and stop"
    end = time.time() + timeout
    while True:
        started = time.time()
        r = dev_gg.request("POST", ACTIONS, json={"lineId": line_id, "action": action})
        if r.status_code != 503 or time.time() >= end:  # 503: the previous action is still being sent
            break
        time.sleep(2)
    assert r.status_code == 200, "%s for %d: HTTP %d %s" % (action, line_id, r.status_code, r.text)
    assert serial_log.wait_for("Transmission finished.", started, timeout=timeout), "the transmission finished"
    return serial_log.lines_since(started)


def sent_for(logged, action):
    marker = "Action '%s' is sent for the line setting " % action
    hits = [line.split(marker, 1)[1].rstrip(".") for line in logged if marker in line]
    return hits[0] if hits else None


@pytest.mark.parametrize("line_id, expected", [(line, setting) for line, _, _, _, setting in LINES],
                         ids=["from the detectors", "set by hand", "taken from a packet", "not known"])
def test_line_test_is_sent_for_the_line_setting(dev_gg, serial_log, lines, line_id, expected):
    try:
        logged = transmit(dev_gg, serial_log, line_id, "line-test-start")
        assert sent_for(logged, "line-test-start") == expected
    finally:
        logged = transmit(dev_gg, serial_log, line_id, "line-test-stop")
    assert sent_for(logged, "line-test-stop") == expected


def test_line_setting_changed_by_hand_is_used_at_once(dev_gg, serial_log, lines):
    dev_gg.set_lines([dict(line, lineCodeSource=LINE_BY_HAND, lineCode=line_code("F", 7)) if line["id"] == NOT_KNOWN
                      else line for line in dev_gg.lines()])
    time.sleep(1)
    try:
        assert sent_for(transmit(dev_gg, serial_log, NOT_KNOWN, "line-test-start"), "line-test-start") == "F.7"
    finally:
        transmit(dev_gg, serial_log, NOT_KNOWN, "line-test-stop")


def test_unknown_line_is_refused(dev_gg, lines):
    unknown = testdata.TEST_LINE + 0x1F
    assert unknown not in [line["id"] for line in dev_gg.lines()]
    assert dev_gg.request("POST", ACTIONS, json={"lineId": unknown, "action": "line-test-stop"}).status_code == 500
