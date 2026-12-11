"""Logging does not cost the reception - at any level, with every output switched on.

Every log line of the firmware and of its libraries is formatted by the task that logs it and stored in a
buffer in RAM; everything else - the serial port, the log files, the syslog server, the web interface - is the
work of one task of the lowest priority. At verbose level an idle gateway logs around ten thousand lines per
minute, some of them from the task that receives the radio packets.

Measured as in test_reception_after_a_change.py: the copies of one frame that reach a WebSocket logger client,
and the times at which the gateway read them from the radio chip. The outputs are all on meanwhile: the serial
port at verbose, the files at debug, a syslog server (a UDP socket of this PC) at debug and a reader of the
"log" events. The log settings are put back; the log files written are deleted - the test does not run if
Dev-GG holds log files already.
"""
import re
import socket
import struct
import threading
import time
from urllib.parse import urlsplit

import pytest
from bench import simulator as sim
from bench import testdata
from bench.events import EventStream
from bench.logger import connect_logger

LINE = testdata.TEST_LINE + 3
DEVICE = 900271
COPIES = 300          # 10 ms apart: three seconds
LOSS = 1              # copies that may be missing: none is lost to the log, one may be to the air
ALARM_LOSS = 30       # as in test_reception_after_a_change.py: an alarm is written while its copies come in
APART_MS = 30         # the gateway never reads two copies further apart than this (they are sent 10 ms apart)
SETTINGS, STATUS, FILE = "/rest/logSettings", "/rest/log/status", "/rest/log/file"
INFO, DEBUG, VERBOSE = 3, 4, 5
NAMES = {INFO: "info", DEBUG: "debug", VERBOSE: "verbose"}


@pytest.fixture(scope="module")
def copies(dev_gg, made_up):
    """copies(simulator, frame, title) -> how many copies of the frame reached a logger client."""
    found = dev_gg.get("/rest/wslogger")
    dev_gg.post("/rest/wslogger", {"wsLoggerEnabled": True})
    received = []
    tool = connect_logger(dev_gg, "?client=regression-logging")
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
        simulator.send(frame, title, repeat=COPIES, settle=COPIES * 0.0105 + 4)
        got = [d for d in received[start:] if frame[3:] in d]
        count.read_ms = [struct.unpack("<Q", d[:8])[0] / 1000.0 for d in got]
        return len(got)

    count.read_ms = []
    yield count
    tool.close()
    dev_gg.post("/rest/wslogger", found)


@pytest.fixture(scope="module")
def registered(made_up):
    made_up(testdata.detector(DEVICE, "Regression Logging", line_id=LINE))
    time.sleep(3)


@pytest.fixture(scope="module")
def all_outputs(dev_gg):
    """Every output of the log on; set_level(level) sets the level of the firmware. Put back afterwards."""
    found = dev_gg.get(SETTINGS)
    if dev_gg.get(STATUS)["file"]["files"]:
        pytest.skip("Dev-GG holds log files and this test deletes all of them - delete them yourself "
                    "(System > Log) to have it run")
    gateway_host = urlsplit(dev_gg.base).hostname
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.connect((gateway_host, 9))
    own_address = probe.getsockname()[0]
    probe.close()
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind((own_address, 0))
    writable = {k: v for k, v in found.items() if not k.endswith("_max_level")}
    outputs = dict(writable, serial_level=VERBOSE, file_level=DEBUG, syslog_level=DEBUG, syslog_host=own_address,
                   syslog_port=server.getsockname()[1], guest_level=found["guest_level"])

    def set_level(level):
        dev_gg.post(SETTINGS, dict(outputs, level=level))
        time.sleep(3)

    set_level.left_out_before = dev_gg.get(STATUS)["file"]["dropped"]  # counted since the start of the gateway
    try:
        with EventStream(dev_gg, "log") as reader:
            set_level.reader = reader
            yield set_level
    finally:
        dev_gg.post(SETTINGS, writable)
        server.close()
        time.sleep(1)
        dev_gg.request("DELETE", FILE)
        assert dev_gg.get(SETTINGS) == found
        assert dev_gg.get(STATUS)["file"]["files"] == 0


def apart(copies):
    read = copies.read_ms
    return [b - a for a, b in zip(read, read[1:])]


@pytest.mark.parametrize("level", [INFO, DEBUG, VERBOSE], ids=lambda level: NAMES[level])
def test_no_copy_is_lost_to_the_log(dev_gg, copies, simulator, registered, all_outputs, level):
    all_outputs(level)
    before = dev_gg.get(STATUS)
    got = copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=0x05),
                 "Logging at %s: a frame that changes nothing" % NAMES[level])
    after = dev_gg.get(STATUS)
    logged = [b - a for a, b in zip(before["lines"], after["lines"])]
    print("logging at %s: %d of %d copies, at most %.1f ms apart; lines logged meanwhile (error ... verbose): %s" % (
        NAMES[level], got, COPIES, max(apart(copies) or [0]), logged))
    assert got >= COPIES - LOSS, "%d of %d copies at %s level (lines logged meanwhile: %s)" % (
        got, COPIES, NAMES[level], logged)
    assert max(apart(copies)) < APART_MS, "the reception stood still for %.0f ms" % max(apart(copies))
    # ... and the log was really at work meanwhile
    assert after["level"] == level
    assert not any(logged[level:]), "lines above the level were logged: %s" % logged
    if level <= DEBUG:
        assert after["file"]["dropped"] == before["file"]["dropped"], "lines were left out of the files"
    if level >= DEBUG:
        assert sum(logged) > 20, "next to nothing was logged at %s level: %s" % (NAMES[level], logged)
        assert after["syslog"]["sent"] > before["syslog"]["sent"], "nothing went to the syslog server"
        assert after["event_lines"] > before["event_lines"], "nothing went to the reader of the events"
        assert all_outputs.reader.since(0, "log")


def test_an_alarm_at_verbose_level(dev_gg, copies, simulator, registered, all_outputs):
    """A frame that changes something and is written to flash at once, with everything logged about it."""
    all_outputs(VERBOSE)
    try:
        got = copies(simulator, sim.status_change(DEVICE, set_mask=sim.ALARM, line=LINE, code=0x05),
                     "Logging at verbose: alarm")
        start = apart(copies)[:5]
        print("alarm at verbose: %d of %d copies, at most %.1f ms apart" % (got, COPIES, max(apart(copies) or [0])))
        assert dev_gg.device(DEVICE)["isAlarming"]
    finally:
        ended = copies(simulator, sim.status_change(DEVICE, cleared_mask=sim.ALARM, line=LINE, code=0x05),
                       "Logging at verbose: alarm end")
    end = apart(copies)[:5]
    assert not dev_gg.device(DEVICE)["isAlarming"]
    assert got >= COPIES - ALARM_LOSS and ended >= COPIES - ALARM_LOSS, "%d and %d of %d copies" % (got, ended, COPIES)
    assert max(start) < 15 and max(end) < 15, "the copies after the first one are missing: %s / %s ms apart" % (
        start, end)


def test_the_files_took_what_was_logged(dev_gg, all_outputs):
    """After the tests above: the files hold lines up to debug and stay in their size. Up to debug level no
    line was left out (checked above). At verbose level the gateway logs more debug lines than the flash takes
    while it receives - what is missing is counted, and the file says where."""
    all_outputs(INFO)
    with EventStream(dev_gg, "gg-test-no-such-event"):  # a warning line: with the next line the files are told
        time.sleep(0.5)                                 # how many were missing before it
    time.sleep(11)  # the last block is written 10 s after its first line at the latest
    status = dev_gg.get(STATUS)
    assert status["file"]["bytes"] > 10000, status["file"]
    assert status["file"]["bytes"] <= status["file"]["max_bytes"] + 8192
    text = dev_gg.request("GET", FILE).text
    assert "\nD (" in text and "\nV (" not in text
    told = sum(int(count) for count in re.findall(r": (\d+) lines are missing here", text))
    left_out = status["file"]["dropped"] - all_outputs.left_out_before
    assert told == left_out, "the files say %d lines are missing, the status %d" % (told, left_out)
    print("lines left out of the files at verbose level: %d of %d written" % (told, text.count("\n")))
