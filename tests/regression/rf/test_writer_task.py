"""What the packet reception changes is written to flash by the writer task, not by the reception itself.

Up to v1.6.2 the task that receives the radio packets wrote the device list itself, and was deaf meanwhile:
a second event that fell into the write of the first was received from its later copies only - a module
repeats a message for about three seconds, and a long list took longer than that to write. Now it only marks
the file; the writer task writes - at the latest five seconds after the first change that is not saved, one
write for all changes until then - and the start and the end of an alarm at once. A restart writes what is
pending first. A change made over REST is written by its own request, as before. The device list is a file
per smoke detector: a write takes the files of the detectors that changed, not the list.

When the writer task writes it says so in the serial log; without DEV_GG_SERIAL_PORT the tests that look for
that are skipped.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from conftest import status_of, wait_for

A, B, C = 900223, 900224, 900225
NEW_LINE = testdata.TEST_LINE + 0x0C   # not registered: learned from an alarm
ON_NEW_LINE = 900226
DEVICES_WRITTEN = "/config/gateway-devices.json written by the writer task"
LINES_WRITTEN = "/config/alarm-lines.json written by the writer task"
GATEWAY_SETTINGS = "/rest/gateway-settings"
DEADLINE_S = 5


def battery_low(dev_gg, device_id):
    return bool(status_of(dev_gg, device_id).get(sim.BATTERY_LOW, {}).get("active"))


def battery(device_id, low):
    mask = {"set_mask": sim.BATTERY_LOW} if low else {"cleared_mask": sim.BATTERY_LOW}
    return sim.status_change(device_id, **mask)


def writes_since(serial_log, since, what=DEVICES_WRITTEN):
    return [line for line in serial_log.lines_since(since) if what in line]


def seconds_until_written(serial_log, since, what=DEVICES_WRITTEN, timeout=15):
    """Seconds from `since` until the writer task reports the write, None if it does not."""
    return (time.time() - since) if serial_log.wait_for(what, since, timeout=timeout) else None


@pytest.fixture(scope="module")
def detectors(dev_gg, made_up):
    found = dev_gg.get(GATEWAY_SETTINGS)
    for device_id, name in ((A, "A"), (B, "B"), (C, "C")):
        made_up(testdata.detector(device_id, "Regression Writer " + name))
    made_up(testdata.detector(ON_NEW_LINE, "Regression Writer New Line", line_id=NEW_LINE))
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Regression writer task")])
    time.sleep(8)  # what the set-up changed is on flash: nothing of it is pending any more
    yield
    dev_gg.post(GATEWAY_SETTINGS, found)
    dev_gg.post("/rest/end-alarms", {"alarmBlockingTime": 0})
    dev_gg.post("/rest/end-alarmblocking", {})


@pytest.fixture
def log(serial_log):
    if not serial_log.available:
        pytest.skip("the writes of the writer task are read from the serial log (DEV_GG_SERIAL_PORT)")
    return serial_log


def test_second_event_right_after_the_first_arrives(dev_gg, simulator, detectors):
    """Detector A reports for 0.3 s, 0.1 s later detector B does."""
    simulator.send_two(battery(A, True), battery(B, True), "Two events in quick succession")
    assert wait_for(lambda: battery_low(dev_gg, A), timeout=8), "the first event"
    assert wait_for(lambda: battery_low(dev_gg, B), timeout=8), "the second event, 0.4 s after the first"
    time.sleep(DEADLINE_S + 3)  # written before the next test starts its clock


def test_changes_are_written_together_when_the_deadline_is_up(dev_gg, simulator, detectors, log):
    sent = simulator.send_two(battery(A, False), battery(B, False), "Two changes, one write")
    assert wait_for(lambda: not battery_low(dev_gg, A) and not battery_low(dev_gg, B), timeout=8)
    assert writes_since(log, sent) == [], "not written by the reception, and not yet by the writer task"
    took = seconds_until_written(log, sent)
    assert took is not None, "the writer task wrote the device list"
    assert DEADLINE_S - 1 <= took <= DEADLINE_S + 3, "at the deadline after the FIRST change (%.1f s)" % took
    assert "(deadline, " in writes_since(log, sent)[0]
    assert ", 2 files in " in writes_since(log, sent)[0], "the files of the two detectors, nothing else"
    time.sleep(DEADLINE_S + 2)
    assert len(writes_since(log, sent)) == 1, "one write for both changes"


def test_alarm_is_written_at_once(dev_gg, simulator, detectors, log):
    sent = simulator.send(sim.status_change(A, set_mask=sim.ALARM), "Alarm start (writer task)")
    assert wait_for(lambda: dev_gg.device(A)["isAlarming"], timeout=8)
    took = seconds_until_written(log, sent, timeout=4)
    assert took is not None and took < 3, "the alarm does not wait for the deadline"
    assert "(at once, " in writes_since(log, sent)[0]
    assert ", 1 files in " in writes_since(log, sent)[0], "the file of the alarming detector, nothing else"


def test_end_of_the_alarm_is_written_at_once(dev_gg, simulator, detectors, log):
    time.sleep(3)
    sent = simulator.send(sim.status_change(A, cleared_mask=sim.ALARM), "Alarm end (writer task)")
    assert wait_for(lambda: not dev_gg.device(A)["isAlarming"], timeout=8)
    took = seconds_until_written(log, sent, timeout=4)
    assert took is not None and took < 3
    assert "(at once, " in writes_since(log, sent)[0]


def test_alarm_line_learned_from_a_packet_is_left_to_the_writer_task(dev_gg, simulator, detectors, log):
    dev_gg.post(GATEWAY_SETTINGS, dict(dev_gg.get(GATEWAY_SETTINGS), add_alarm_line_from_alarm_packet=True))
    time.sleep(2)
    assert NEW_LINE not in [line["id"] for line in dev_gg.lines()]
    sent = simulator.send(sim.status_change(ON_NEW_LINE, set_mask=sim.ALARM, line=NEW_LINE), "Alarm on a new line")
    assert wait_for(lambda: NEW_LINE in [line["id"] for line in dev_gg.lines()], timeout=8), "the line is listed at once"
    took = seconds_until_written(log, sent, what=LINES_WRITTEN)
    assert took is not None, "the writer task wrote the alarm lines"
    assert took >= DEADLINE_S - 1, "the line waits for the deadline - only the alarm itself is written at once"
    simulator.send(sim.status_change(ON_NEW_LINE, cleared_mask=sim.ALARM, line=NEW_LINE), "Alarm end on the new line",
                   settle=4)


def test_change_right_before_a_restart_is_kept(dev_gg, simulator, detectors):
    """The restart comes within the deadline: what is pending is written first."""
    simulator.send(battery(C, True), "A change right before a restart", repeat=5)
    assert wait_for(lambda: battery_low(dev_gg, C), timeout=5)
    dev_gg.restart()
    time.sleep(5)
    assert battery_low(dev_gg, C), "the change made two seconds before the restart"
    assert NEW_LINE in [line["id"] for line in dev_gg.lines()], "and the alarm line learned from a packet"
    assert not battery_low(dev_gg, A) and not battery_low(dev_gg, B)


def test_change_over_rest_is_written_by_its_request(dev_gg, detectors, log):
    """As before: the request answers when the change is on flash. The writer task has nothing to do with it."""
    device = dev_gg.device(B)
    t = time.time()
    dev_gg.put_device(dict(device, location="Regression Writer B changed"))
    time.sleep(DEADLINE_S + 3)
    assert writes_since(log, t) == [], "nothing left to the writer task"
    dev_gg.restart()
    time.sleep(5)
    assert dev_gg.device(B)["location"] == "Regression Writer B changed"
    dev_gg.put_device(dict(dev_gg.device(B), location="Regression Writer B"))
