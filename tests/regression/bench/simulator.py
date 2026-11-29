"""The radio simulator of the bench: frames of made-up radio modules, sent on a made-up alarm line.

The simulator keeps a list of blocks; each block is one frame, sent `repeat` times. A test writes its frame
into the first block, switches the other blocks off and starts the simulation. When the tests are through,
the simulator gets back the blocks it had.

Every frame is checked before it is sent: a made-up alarm line, made-up radio modules, and only status
changes (alarm, faults) and radio link supervision. Commissioning and line tests are never sent.
"""
import copy
import itertools
import struct
import time

import requests

from . import testdata

# Positions in a frame (src/GeniusPacket.h)
DEST_LINE_CODE, ORIGIN_LINE_CODE, ORIGIN_ID, SENDER_LINE_CODE, SENDER_ID, LINE_ID = 3, 8, 9, 13, 14, 18
SEQUENCE, FAMILY, TYPE = 23, 26, 27

FAMILY_STATUS, FAMILY_LINE_CLOCK, FAMILY_SUPERVISION = 0x00, 0x22, 0x33
ALLOWED_FAMILIES = (FAMILY_STATUS, FAMILY_LINE_CLOCK, FAMILY_SUPERVISION)

# Status flags of a status change frame (src/GeniusDeviceStatus.h)
ALARM, DEVICE_FAULT, BATTERY_LOW, RADIO_FAULT, MUTED, DISMOUNTED = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20
REPORTED_MISSING = 0x10000  # gateway-defined, not on the air

_sequence = itertools.count(int(time.time()) & 0xFF)


def module_of(device_id):
    """Serial number of the radio module of a made-up smoke detector (bench.testdata.detector)."""
    return device_id + 70000000


def detector_of(device_id):
    return device_id + 80000000


def is_made_up_module(serial):
    return (serial - 70000000) in testdata.TEST_DEVICE_IDS


def line_code(letter, number):
    return testdata.line_code(letter, number)


def _next_sequence():
    # a gateway ignores a frame identical to the last one it received - also from an earlier run
    return next(_sequence) & 0xFF


def status_change(device_id, set_mask=0, cleared_mask=0, line=testdata.TEST_LINE, code=0, sender=None):
    """Status change of a made-up smoke detector, sent by its own radio module (36 bytes) - or forwarded
    by the module `sender`. `code` is the line code (rotary position) of the modules."""
    module = module_of(device_id)
    frame = (bytes([0x02, 0xCC, 0x18, code]) + b"\xff\xff\xff\xff" + bytes([code]) + struct.pack(">I", module)
             + bytes([code]) + struct.pack(">I", sender or module) + struct.pack(">I", line)
             + bytes([0x0F, _next_sequence(), 0x48, 0x00, FAMILY_STATUS, 0x00])
             + struct.pack("<HH", set_mask, cleared_mask) + struct.pack("<I", detector_of(device_id)))
    assert len(frame) == 36
    return frame


def _supervision_header(origin, sender, flags, line, code):
    return (bytes([0x02, 0xAB, 0x01, code]) + b"\xff\xff\xff\xff" + bytes([code]) + struct.pack(">I", origin)
            + bytes([code]) + struct.pack(">I", sender) + struct.pack(">I", line)
            + bytes([0x0F, _next_sequence(), flags, 0x00]))


def supervision_series(origin, sender=None, line=testdata.TEST_LINE, code=0x03):
    """Daily series of the radio link supervision of a module (28 bytes). `sender` relays it."""
    frame = _supervision_header(origin, sender or origin, 0x20, line, code) + bytes([FAMILY_SUPERVISION, 0x00])
    assert len(frame) == 28
    return frame


def module_missing(reporter, lost, line=testdata.TEST_LINE, code=0x03):
    """`reporter` reports the radio module `lost` as missing (32 bytes)."""
    frame = (_supervision_header(reporter, reporter, 0x24, line, code) + bytes([FAMILY_SUPERVISION, 0x02])
             + struct.pack(">I", lost))
    assert len(frame) == 32
    return frame


def module_present(confirmer, heard, line=testdata.TEST_LINE, code=0x03):
    """`confirmer` answers a "module missing" report: it hears `heard` (32 bytes)."""
    frame = (_supervision_header(confirmer, confirmer, 0x24, line, code) + bytes([FAMILY_SUPERVISION, 0x03])
             + struct.pack(">I", heard))
    assert len(frame) == 32
    return frame


def check_frame(frame):
    """Raise unless the frame may be sent from the bench."""
    line = struct.unpack(">I", frame[LINE_ID:LINE_ID + 4])[0]
    origin = struct.unpack(">I", frame[ORIGIN_ID:ORIGIN_ID + 4])[0]
    sender = struct.unpack(">I", frame[SENDER_ID:SENDER_ID + 4])[0]
    if not testdata.is_test_line(line):
        raise ValueError("frame for alarm line %d - only made-up lines are sent" % line)
    if not (is_made_up_module(origin) and is_made_up_module(sender)):
        raise ValueError("frame of radio module %d / %d - only made-up modules are sent" % (origin, sender))
    if frame[FAMILY] not in ALLOWED_FAMILIES:
        raise ValueError("message family 0x%02x - only status changes and radio link supervision are sent" % frame[FAMILY])
    if frame[FAMILY] == FAMILY_SUPERVISION and frame[TYPE] in (0x02, 0x03):
        if len(frame) < 32:
            raise ValueError("supervision report without the radio module it names")
        named = struct.unpack(">I", frame[28:32])[0]
        if not is_made_up_module(named):
            raise ValueError("supervision frame names radio module %d - only made-up modules" % named)


class Simulator:
    # The simulator refuses a start while it still sends ("Simulation already running.") and has no way to
    # ask whether it does. A run takes about `repeat` x (pause after a frame + the frame itself).
    FRAME_MS = 15
    MARGIN_S = 0.5
    BUSY_TIMEOUT_S = 30

    def __init__(self, base_url):
        self.base = base_url.rstrip("/")
        self.found = None
        self._busy_until = 0.0

    def _wait_until_idle(self):
        left = self._busy_until - time.time()
        if left > 0:
            time.sleep(left)

    def _start(self):
        """Start the simulation; while the simulator still sends, try again."""
        end = time.time() + self.BUSY_TIMEOUT_S
        while True:
            r = requests.post(self.base + "/rest/simulation/start", timeout=30)
            if r.status_code == 400 and "already running" in r.text and time.time() < end:
                time.sleep(0.5)
                continue
            r.raise_for_status()
            return time.time()

    def config(self):
        r = requests.get(self.base + "/rest/simulation", timeout=10)
        r.raise_for_status()
        return r.json()

    def _store(self, config):
        r = requests.post(self.base + "/rest/simulation", json=config, timeout=10)
        r.raise_for_status()

    def remember(self):
        """Note the blocks the simulator has, to give them back with restore()."""
        self.found = self.config()
        if not self.found.get("blocks"):
            raise RuntimeError("the simulator has no blocks to put a frame into")
        return self.found

    def send(self, frame, title, repeat=None, settle=0.0):
        """Send one frame - checked first - as the first block, the others switched off. Returns the time
        the simulation started."""
        check_frame(frame)
        config = copy.deepcopy(self.found or self.remember())
        block = config["blocks"][0]
        block.update(packet_data=list(frame), active=True, title=title[:60],
                     description="Regression suite, made-up radio modules and alarm line")
        if repeat is not None:
            block["repeat"] = repeat
        for other in config["blocks"][1:]:
            other["active"] = False
        self._wait_until_idle()  # the frame of a running simulation must not change under it
        self._store(config)
        if self.config()["blocks"][0]["packet_data"] != list(frame):
            raise RuntimeError("the simulator did not take the frame")
        started = self._start()
        self._busy_until = started + block["repeat"] * (block.get("pause_after", 100) + self.FRAME_MS) / 1000.0 \
            + self.MARGIN_S
        if settle:
            time.sleep(settle)
        return started

    def restore(self):
        self._wait_until_idle()
        if self.found is not None:
            self._store(self.found)
            if self.config() != self.found:
                raise RuntimeError("the simulator did not take its blocks back")
