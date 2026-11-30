"""What a change costs the reception. The gateway writes its device list to flash in the task that receives the
radio packets, on purpose: a packet is handled completely before the next one, and the frames that arrive
meanwhile are lost - a controlled loss, since a module sends every frame hundreds of times (10 ms apart) and
other modules forward it.

Measured with the copies of one frame that reach a WebSocket logger client (the gateway hands it every
packet it receives): a frame that changes nothing costs nothing; after a change the gateway hears the
following copies again as soon as the write is done. How long that takes grows with the device list - about
0.2 s with two detectors, 0.8 s with eleven, 3.7 s with fifty full activity logs (2026-11-30) - so the bound
checked here only holds for the short list of the test.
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
GAP_MS = 700          # the longest a change may keep the gateway from listening, with this short list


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
    """Its line setting is learned and the flag it reports becomes OK: the list is written."""
    got = copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                 "Reception: first packet")
    assert got >= COPIES - GAP_MS / 10, "the gateway listens again after the write"


def test_frame_that_changes_nothing_costs_nothing(copies, simulator, registered):
    got = copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                 "Reception: nothing changes")
    assert got >= COPIES * 0.9


def test_battery_warning(copies, simulator, registered):
    got = copies(simulator, sim.status_change(DEVICE, set_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                 "Reception: battery low")
    assert got >= COPIES - GAP_MS / 10, "the gateway listens again after the write"
    assert got < COPIES, "the copy that brought the change is handled before the next ones"
