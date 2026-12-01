"""What a change costs the reception: next to nothing, since the task that receives the radio packets no
longer writes to flash itself. Up to v1.6.2 it wrote the device list after the first copy of a frame that
changed something and was deaf meanwhile - 0.3 s with two detectors, 1.3 s with eleven, 5.5 to 6 s with fifty
full activity logs; every copy sent in that time was missed. A module repeats a message for about three
seconds, so no event was lost by that - but with fifty detectors the write was longer than those repetitions.
Now the writer task writes: five seconds after the change, when its copies are through, or - for an alarm -
at once, while they still come in.

Measured with the copies of one frame that reach a WebSocket logger client (the gateway hands it every
packet it receives). While the writer task writes, the flash driver stops every task for about 35 ms per
4 KB block; the bound for the alarm holds for the short list of the test.

The copies follow each other without a pause: the first byte of the next one reaches the receive buffer of
the radio chip 1.9 ms after the end of the one before. Up to v1.6.2 the receiving task emptied that buffer
whenever it held data after a packet was handled - and handling the first copy of an alarm takes longer than
1.9 ms. That cut off the second copy, and the restart of the receiver after it cost the third. The logger
client gets every copy with the time it was read from the radio chip, which shows it: the first copies of
an alarm follow each other 10 ms apart, not 30.
"""
import socket
import struct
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
FIRST = 6             # copies at the start of a frame that must follow each other
APART_MS = 15         # ... at most this far apart (they are sent 10 ms apart)
STALL_COPIES = 1200   # twelve seconds: enough to fill the buffers of a client that reads nothing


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

    def count(simulator, frame, title, repeat=COPIES):
        start = len(received)
        simulator.send(frame, title, repeat=repeat, settle=repeat * 0.0105 + 4)
        got = [d for d in received[start:] if frame[3:] in d]
        # a logger message starts with the time the packet was read from the radio chip, in microseconds
        count.read_ms = [struct.unpack("<Q", d[:8])[0] / 1000.0 for d in got]
        return len(got)

    count.read_ms = []

    yield count
    tool.close()
    dev_gg.post("/rest/wslogger", found)


@pytest.fixture(scope="module")
def registered(made_up):
    made_up(testdata.detector(DEVICE, "Regression Reception", line_id=LINE))
    time.sleep(3)


def first_copies_apart(copies):
    """Milliseconds between the first copies of the frame sent last, as the gateway read them."""
    read = copies.read_ms[:FIRST]
    assert len(read) == FIRST, "only %d copies arrived" % len(read)
    return [round(b - a, 1) for a, b in zip(read, read[1:])]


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
    apart = first_copies_apart(copies)
    assert got >= COPIES - LOSS, "nothing is written while the copies come in"
    assert max(apart) < APART_MS, "the copies after the first one of a change are missing: %s ms apart" % apart


def test_alarm_is_written_while_its_copies_come_in(copies, simulator, registered, dev_gg):
    """The alarm is written at once - by the writer task, between whose flash operations the reception
    goes on."""
    got = copies(simulator, sim.status_change(DEVICE, set_mask=sim.ALARM, line=LINE, code=0x05), "Reception: alarm")
    start = first_copies_apart(copies)
    assert dev_gg.device(DEVICE)["isAlarming"]
    assert got >= COPIES - ALARM_LOSS, "most copies get through although the list is being written"
    ended = copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.ALARM, line=LINE, code=0x05),
                   "Reception: alarm end")
    end = first_copies_apart(copies)
    assert not dev_gg.device(DEVICE)["isAlarming"]
    assert ended >= COPIES - ALARM_LOSS
    assert max(start) < APART_MS, "the copies after the first one of an alarm are missing: %s ms apart" % start
    assert max(end) < APART_MS, "the copies after the first one of an alarm end are missing: %s ms apart" % end


def test_logger_client_that_takes_nothing_does_not_hold_up_the_reception(copies, simulator, registered, dev_gg):
    """The packets go to the logger clients through a queue and a task of their own. A client that reads
    nothing makes that task wait - one second, then the client is disconnected - while the reception goes
    on: the other client gets every copy, read from the radio chip 10 ms after the one before."""
    name = "regression-stalled"
    stalled = websocket.create_connection(dev_gg.ws_base + "/ws/logger?client=" + name, timeout=5,
                                          sockopt=((socket.SOL_SOCKET, socket.SO_RCVBUF, 1024),))
    try:
        listed = lambda: any(c.get("name") == name for c in dev_gg.get("/rest/wslogger/clients")["clients"])  # noqa: E731
        assert listed()
        got = copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                     "Reception: a client that takes nothing", repeat=STALL_COPIES)
        simulator.is_through()  # twelve seconds of copies and four more were waited for
        assert not listed(), "the client that read nothing is still connected - the test did not stall it"
        read = copies.read_ms
        apart = [b - a for a, b in zip(read, read[1:])]
        assert got >= STALL_COPIES - LOSS, "the other client got %d of %d copies" % (got, STALL_COPIES)
        assert max(apart) < 2 * APART_MS, "the reception stood still for %.0f ms" % max(apart)
    finally:
        stalled.close()
