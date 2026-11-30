"""Does the gateway keep listening while it applies what a packet changed? A radio module sends each frame many
times (and other modules forward it), so one copy is enough - but the frames of other modules that come
meanwhile are the ones that matter. Measured with the copies of one frame (30, about 3.5 s), at a WebSocket
logger client (the gateway hands it every packet it receives).

Found on 2026-11-30: a frame that changes nothing - 28 of 30 copies; a battery warning of a registered
detector - about 19; the first packet of a detector (line setting learned) - 11; with a fault on top - 1 of 30,
nothing for over 3 s. The status is
written to flash in the reception task (FSPersistence), and the GPIO interrupt service is not IRAM-safe.
Pinned as known faults (xfail) until that is changed.
"""
import threading
import time

import pytest
import websocket

from bench import simulator as sim
from bench import testdata

LINE = testdata.TEST_LINE + 3
DEVICE = 900269
COPIES = 30


@pytest.fixture(scope="module")
def copies(dev_gg, made_up):
    """copies(frame) -> how many copies of it reached a logger client."""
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
        simulator.send(frame, title, repeat=COPIES, settle=6)
        return sum(1 for d in received[start:] if frame[3:] in d)

    yield count
    tool.close()
    dev_gg.post("/rest/wslogger", found)


@pytest.fixture(scope="module")
def registered(made_up):
    made_up(testdata.detector(DEVICE, "Regression Reception", line_id=LINE))
    time.sleep(3)


@pytest.mark.xfail(strict=False, reason="copies are lost while the gateway applies the change (2026-11-30)")
def test_first_packet_teaches_the_line_setting(copies, simulator, registered):
    """The first packet of the detector: its line setting is learned and the flag it reports becomes OK."""
    assert copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                  "Reception: first packet") >= COPIES * 0.8


def test_frame_that_changes_nothing(copies, simulator, registered):
    assert copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                  "Reception: nothing changes") >= COPIES * 0.8


@pytest.mark.xfail(strict=False, reason="copies are lost while the gateway applies the change (2026-11-30)")
def test_battery_warning(copies, simulator, registered):
    assert copies(simulator, sim.status_change(DEVICE, set_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                  "Reception: battery low") >= COPIES * 0.8


def test_frames_after_the_change_are_heard_again(copies, simulator, registered):
    """Whatever was lost: the gateway listens again afterwards."""
    simulator.send(sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                   "Reception: battery ok", settle=4)
    assert copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                  "Reception: nothing changes again") >= COPIES * 0.8
