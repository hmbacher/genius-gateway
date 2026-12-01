"""What a change costs the reception: next to nothing, since the task that receives the radio packets no
longer writes to flash itself. Up to v1.6.2 it wrote the device list after the first copy of a frame that
changed something and was deaf meanwhile - 0.2 s with two detectors, 0.8 s with eleven, 3.7 s with fifty
full activity logs; every copy sent in that time was missed. A module repeats a message for about three
seconds, so no event was lost by that - but with fifty detectors the write was longer than those repetitions.
Now the writer task writes: five seconds after the change, when its copies are through, or - for an alarm -
at once, while they still come in.

Measured with the copies of one frame that reach a WebSocket logger client (the gateway hands it every
packet it receives). While the writer task writes, the flash driver stops every task for about 35 ms per
4 KB block; the bound for the alarm holds for the short list of the test.
"""
import threading
import time

import pytest
import websocket

from bench import simulator as sim
from bench import testdata

LINE = testdata.TEST_LINE + 3
DEVICE = 900269
COPIES = 100          # 10 ms apart: one second
LOSS = 4              # copies a change may cost: the one that brings it is handled before the next ones
ALARM_LOSS = 30       # copies an alarm may cost with this short list: it is written while they come in


@pytest.fixture(scope="module")
def copies(dev_gg, made_up):
    """copies(simulator, frame, title) -> how many copies of the frame reached a logger client."""
    found = dev_gg.get("/rest/wslogger")
    dev_gg.post("/rest/wslogger", {"wsLoggerEnabled": True})
    received = []
    tool = websocket.create_connection(dev_gg.ws_base + "/ws/logger?client=regression-reception", timeout=5)
    tool.recv()
    tool.settimeout(None)

    def read():
        while True:
            try:
                _, data = tool.recv_data()
            except Exception:  # noqa: BLE001 - closed at the end
                return
            received.append(bytes(data))

    threading.Thread(target=read, daemon=True).start()

    def count(simulator, frame, title):
        start = len(received)
        simulator.send(frame, title, repeat=COPIES, settle=5)
        return sum(1 for d in received[start:] if frame[3:] in d)

    yield count
    tool.close()
    dev_gg.post("/rest/wslogger", found)


@pytest.fixture(scope="module")
def registered(made_up):
    made_up(testdata.detector(DEVICE, "Regression Reception", line_id=LINE))
    time.sleep(3)


def test_first_packet_of_a_detector(copies, simulator, registered):
    """Its line setting is learned and the flag it reports becomes OK: left to the writer task."""
    got = copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                 "Reception: first packet")
    assert got >= COPIES - LOSS, "nothing is written while the copies come in"


def test_frame_that_changes_nothing_costs_nothing(copies, simulator, registered):
    got = copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                 "Reception: nothing changes")
    assert got >= COPIES - LOSS


def test_battery_warning(copies, simulator, registered):
    got = copies(simulator, sim.status_change(DEVICE, set_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                 "Reception: battery low")
    assert got >= COPIES - LOSS, "nothing is written while the copies come in"


def test_alarm_is_written_while_its_copies_come_in(copies, simulator, registered, dev_gg):
    """The alarm is written at once - by the writer task, between whose flash operations the reception
    goes on."""
    got = copies(simulator, sim.status_change(DEVICE, set_mask=sim.ALARM, line=LINE, code=0x05), "Reception: alarm")
    assert dev_gg.device(DEVICE)["isAlarming"]
    assert got >= COPIES - ALARM_LOSS, "most copies get through although the list is being written"
    ended = copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.ALARM, line=LINE, code=0x05),
                   "Reception: alarm end")
    assert not dev_gg.device(DEVICE)["isAlarming"]
    assert ended >= COPIES - ALARM_LOSS
