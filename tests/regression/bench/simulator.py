"""The radio simulator of the bench: frames of made-up radio modules, sent on a made-up alarm line.

The simulator keeps a list of blocks; each block is one frame, sent `repeat` times. A test writes its frame
into the first block, switches the other blocks off and starts the simulation. When the tests are through,
the simulator gets back the blocks it had.

Every frame is checked before it is sent: a made-up alarm line, made-up radio modules, and only status
changes (alarm, faults), radio link supervision and the mount event of an old FM Pro (both family 0x33),
answers to a Signal Probe (never a probe itself - real
modules would answer it), line tests and commissioning - the last two of a made-up module on a made-up line,
for a made-up new line (Hans 2026-11-29: everything may be sent in tests) - and the answer of a made-up module
to the question "who hears me?" of another made-up one (CommissioningProbe response; never the question
itself, which real modules would answer). That answer names no alarm line, as on the air.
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
FAMILY_CONFIG_CHECK_PROBE, FAMILY_COMMISSIONING = 0x55, 0x66
TYPE_PROBE_RESPONSE, TYPE_COMMISSIONING, TYPE_LINE_TEST = 0x08, 0x03, 0x04
TYPE_WHO_HEARS_ME_RESPONSE = 0x01  # family 0x66: CommissioningProbe response
REQUESTER = 28  # ... and the radio module it answers
NO_LINE = 0xFFFFFFFF  # what request and response carry as alarm line
LINE_TEST_START, NETWORK_TEST_START, LINE_TEST_STOP = 0x04, 0x06, 0x00
NEW_LINE_ID = 28  # commissioning: the line the modules are put on
TYPE_MOUNT_EVENT = 0x04  # family 0x33: an old FM Pro reports its detector taken off its base or put back
MOUNT_MOUNTED, MOUNT_DISMOUNTED, MOUNT_REMOVED = 0x00, 0x01, 0x02  # not DISMOUNTED: that is the status flag
# family -> the message types that may be sent (None: all)
ALLOWED = {FAMILY_STATUS: None, FAMILY_LINE_CLOCK: None, FAMILY_SUPERVISION: None,
           FAMILY_CONFIG_CHECK_PROBE: (TYPE_PROBE_RESPONSE,),
           FAMILY_COMMISSIONING: (TYPE_COMMISSIONING, TYPE_LINE_TEST, TYPE_WHO_HEARS_ME_RESPONSE)}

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


def status_change(device_id, set_mask=0, cleared_mask=0, line=testdata.TEST_LINE, code=0, sender=None, hops=0):
    """Status change of a made-up smoke detector, sent by its own radio module (36 bytes) - or forwarded
    by the module `sender`. `code` is the line code (rotary position) of the modules. `hops` is how often
    the copy was passed on: a real copy of `sender` has at least 1, and only one with exactly 1 tells that
    `sender` received the frame from its originator."""
    module = module_of(device_id)
    frame = (bytes([0x02, 0xCC, 0x18, code]) + b"\xff\xff\xff\xff" + bytes([code]) + struct.pack(">I", module)
             + bytes([code]) + struct.pack(">I", sender or module) + struct.pack(">I", line)
             + bytes([0x0F - hops, _next_sequence(), 0x48, 0x00, FAMILY_STATUS, 0x00])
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


def mount_event(device_id, event, line=testdata.TEST_LINE, code=0x03):
    """Mount event of a made-up old FM Pro: its detector taken off its base (MOUNT_DISMOUNTED), put back
    (MOUNT_MOUNTED) or removed (MOUNT_REMOVED) - 29 bytes, flags as captured (0x41 when taken off, 0x20 when put
    back)."""
    flags = 0x41 if event == MOUNT_DISMOUNTED else 0x20
    frame = (_header(module_of(device_id), line, code, flags)
             + bytes([FAMILY_SUPERVISION, TYPE_MOUNT_EVENT, event]))
    assert len(frame) == 29
    return frame


def _header(module, line, code, flags, sender=None):
    """Bytes 0-25 of a frame a made-up radio module originates (and `sender` forwards)."""
    return (bytes([0x02, 0xCC, 0x18, code]) + b"\xff\xff\xff\xff" + bytes([code]) + struct.pack(">I", module)
            + bytes([code]) + struct.pack(">I", sender or module) + struct.pack(">I", line)
            + bytes([0x0F, _next_sequence(), flags, 0x00]))


PROBE_BYTE_30 = 0x28  # what FM Basis X modules (line code 0x00) send at offset 30 of the answer: not the line code


def probe_response(device_id, line=testdata.TEST_LINE, code=0x03, status=0x00, level=None):
    """The answer of a made-up radio module to a Signal Probe (ConfigCheckProbe, 36 bytes). Its line code is in the
    header only, as on the air (2026-12-13): offset 30 holds PROBE_BYTE_30 whatever the line code. `level`: how well
    the module heard the probe in dBm (offset 35); None sends 0, which tells nothing."""
    level_byte = 0 if level is None else level & 0xFF
    frame = (_header(module_of(device_id), line, code, 0x40)
             + bytes([FAMILY_CONFIG_CHECK_PROBE, TYPE_PROBE_RESPONSE, 0x00, status, PROBE_BYTE_30,
                      0x00, 0x60, 0x00, 0x00, level_byte]))
    assert len(frame) == 36
    return frame


def line_test(device_id, line, mode=LINE_TEST_START, code=0x03):
    """Line test (start, network test or stop) started at a made-up radio module (29 bytes)."""
    frame = _header(module_of(device_id), line, code, 0x48) + bytes([FAMILY_COMMISSIONING, TYPE_LINE_TEST, mode])
    assert len(frame) == 29
    return frame


def commissioning(device_id, line, new_line, code=0x03):
    """Commissioning of the made-up line `new_line`, started at a made-up radio module (37 bytes)."""
    now = time.localtime()
    frame = (_header(module_of(device_id), line, code, 0x45) + bytes([FAMILY_COMMISSIONING, TYPE_COMMISSIONING])
             + struct.pack(">I", new_line) + bytes([now.tm_hour, now.tm_min, now.tm_sec, 0x00, 0x00]))
    assert len(frame) == 37
    return frame


def who_hears_me_response(device_id, asked_by, code=0x03, sender=None):
    """A made-up radio module answers the question "who hears me?" of the made-up module `asked_by`
    (CommissioningProbe response, 32 bytes): `device_id` hears `asked_by`. No alarm line. Radio modules do
    not pass it on; `sender` makes a copy that was passed on all the same."""
    frame = (_header(module_of(device_id), NO_LINE, code, 0x20, sender)
             + bytes([FAMILY_COMMISSIONING, TYPE_WHO_HEARS_ME_RESPONSE]) + struct.pack(">I", module_of(asked_by)))
    assert len(frame) == 32
    return frame


def check_frame(frame):
    """Raise unless the frame may be sent from the bench."""
    line = struct.unpack(">I", frame[LINE_ID:LINE_ID + 4])[0]
    origin = struct.unpack(">I", frame[ORIGIN_ID:ORIGIN_ID + 4])[0]
    sender = struct.unpack(">I", frame[SENDER_ID:SENDER_ID + 4])[0]
    who_hears_me = (frame[FAMILY], frame[TYPE]) == (FAMILY_COMMISSIONING, TYPE_WHO_HEARS_ME_RESPONSE)
    if who_hears_me:
        # the one frame without an alarm line: it has to name a made-up module instead
        if line != NO_LINE or len(frame) != 32:
            raise ValueError("answer to 'who hears me?' with an alarm line or of the wrong length")
        asked_by = struct.unpack(">I", frame[REQUESTER:REQUESTER + 4])[0]
        if not is_made_up_module(asked_by):
            raise ValueError("answer to radio module %d - only made-up modules" % asked_by)
    elif not testdata.is_test_line(line):
        raise ValueError("frame for alarm line %d - only made-up lines are sent" % line)
    if not (is_made_up_module(origin) and is_made_up_module(sender)):
        raise ValueError("frame of radio module %d / %d - only made-up modules are sent" % (origin, sender))
    if frame[FAMILY] not in ALLOWED or (ALLOWED[frame[FAMILY]] is not None and frame[TYPE] not in ALLOWED[frame[FAMILY]]):
        raise ValueError("message family/type 0x%02x/0x%02x - not one the bench sends" % (frame[FAMILY], frame[TYPE]))
    if frame[FAMILY] == FAMILY_COMMISSIONING and frame[TYPE] == TYPE_COMMISSIONING:
        new_line = struct.unpack(">I", frame[NEW_LINE_ID:NEW_LINE_ID + 4])[0]
        if not testdata.is_test_line(new_line):
            raise ValueError("commissioning for alarm line %d - only made-up lines" % new_line)
    if frame[FAMILY] == FAMILY_SUPERVISION and frame[TYPE] in (0x02, 0x03):
        if len(frame) < 32:
            raise ValueError("supervision report without the radio module it names")
        named = struct.unpack(">I", frame[28:32])[0]
        if not is_made_up_module(named):
            raise ValueError("supervision frame names radio module %d - only made-up modules" % named)


class Simulator:
    # The simulator refuses a start while it still sends ("Simulation already running.") and has no way to
    # ask whether it does. The copies of a block follow each other 10 ms apart (measured 2026-11-30, as real
    # modules send them) and `pause_after` comes once after the block: 30 copies take 0.3 s. The time
    # assumed below - `repeat` x (pause + frame) - is far on the safe side.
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
        """Start the simulation; while the simulator still sends, try again. Returns the time just before the
        request that started it: the simulator sends before it answers, and the gateway can have reacted
        (and published) by the time the answer is here - a test that looks for messages since a later time
        would miss them (seen on 2026-11-30: the alarm topic after an alarm end)."""
        end = time.time() + self.BUSY_TIMEOUT_S
        while True:
            asked = time.time()
            r = requests.post(self.base + "/rest/simulation/start", timeout=30)
            if r.status_code == 400 and "already running" in r.text and time.time() < end:
                time.sleep(0.5)
                continue
            r.raise_for_status()
            return asked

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

    def send_two(self, first, second, title, repeat=30, pause_ms=100):
        """Send `first` `repeat` times and - `pause_ms` later - `second` `repeat` times: two events in quick
        succession, as two radio modules report them. Both frames are checked first. Returns the time the
        simulation started."""
        for frame in (first, second):
            check_frame(frame)
        config = copy.deepcopy(self.found or self.remember())
        if len(config["blocks"]) < 2:
            raise RuntimeError("the simulator has only one block - two frames need two")
        for block, frame in zip(config["blocks"][:2], (first, second)):
            block.update(packet_data=list(frame), active=True, repeat=repeat, pause_after=pause_ms, title=title[:60],
                         description="Regression suite, made-up radio modules and alarm line")
        for other in config["blocks"][2:]:
            other["active"] = False
        self._wait_until_idle()
        self._store(config)
        if [b["packet_data"] for b in self.config()["blocks"][:2]] != [list(first), list(second)]:
            raise RuntimeError("the simulator did not take the frames")
        started = self._start()
        self._busy_until = started + 2 * repeat * (pause_ms + self.FRAME_MS) / 1000.0 + self.MARGIN_S
        return started

    def is_through(self):
        """For a test that has waited for its copies itself: the time send() assumes - on the safe side - grows
        with the number of copies, and after a long series the next test would wait for minutes."""
        self._busy_until = 0.0

    def restore(self):
        self._wait_until_idle()
        if self.found is not None:
            self._store(self.found)
            if self.config() != self.found:
                raise RuntimeError("the simulator did not take its blocks back")
