"""The log of the gateway: one level for the whole firmware, and outputs with a level of their own.

Every log line - of the application, the Arduino core and the ESP-IDF libraries - goes into a buffer in RAM.
From there the lines are read over HTTP (GET /rest/log) and as events ("log" for administrators, "log-guest"
for the others), written to files and sent to a syslog server. The level of the firmware and the levels of the
outputs are settings of the running gateway (/rest/logSettings, administrators).

The tests change the log settings of Dev-GG and put them back as found. The tests of the files write log files
and delete them again; they do not run if Dev-GG holds log files already. The syslog server is a UDP socket of
this PC; a server that is not found is a name under .invalid, which never resolves.

Lines of the libraries are provoked with HTTP requests: at debug level the HTTP server logs how it reads a
request, the address of it included.
"""
import re
import socket
import time
from urllib.parse import urlsplit

import pytest

from bench.events import EventStream

pytestmark = pytest.mark.device

SETTINGS = "/rest/logSettings"
READ = "/rest/log"
STATUS = "/rest/log/status"
FILE = "/rest/log/file"
REFUSED = (401, 403)
ERROR, WARNING, INFO, DEBUG, VERBOSE = 1, 2, 3, 4, 5
FILE_LINE = re.compile(r"^[EWIDV] \((\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}|\+\d+\.\d{3})\) .+")


def writable(settings):
    """The settings without what the gateway only reports."""
    return {k: v for k, v in settings.items() if k != "max_level"}


@pytest.fixture
def log_settings(dev_gg):
    """The log settings as found, put back after the test: set(level=..., file_level=...) changes them."""
    found = dev_gg.get(SETTINGS)

    def change(**values):
        dev_gg.post(SETTINGS, dict(writable(dev_gg.get(SETTINGS)), **values))

    try:
        yield change
    finally:
        dev_gg.post(SETTINGS, writable(found))
        assert dev_gg.get(SETTINGS) == found


def read_after(gateway, after):
    """Every line after number `after` this user may read, and the number to go on from."""
    lines = []
    for _ in range(200):
        answer = gateway.get(READ, params={"after": after})
        lines += answer["lines"]
        after = answer["next"]
        if not answer["more"]:
            return lines, after
    raise AssertionError("the log never ends")


def position(gateway):
    return gateway.get(STATUS)["newest"]


def provoke(gateway, marker):
    """A request the HTTP server logs at debug level; `marker` is in its address."""
    gateway.request("GET", "/rest/features", params={"gg-test": marker})


def wait_for(condition, timeout=15, step=0.5):
    end = time.time() + timeout
    while True:
        result = condition()
        if result or time.time() >= end:
            return result
        time.sleep(step)


# --- settings -----------------------------------------------------------------------------------------------

def test_settings_are_for_administrators(dev_gg, guest_gg, anonymous_gg):
    settings = dev_gg.get(SETTINGS)
    assert set(writable(settings)) == {"level", "serial_level", "file_level", "syslog_level", "syslog_host",
                                       "syslog_port", "guest_level"}
    assert settings["max_level"] == VERBOSE, "the firmware under test is built with every log line"
    assert "file_max_level" not in settings and "syslog_max_level" not in settings, "every output gets every level"
    for other in (guest_gg, anonymous_gg):
        assert other.request("GET", SETTINGS).status_code in REFUSED
        assert other.request("POST", SETTINGS, json=writable(settings)).status_code in REFUSED
        assert other.request("GET", STATUS).status_code in REFUSED
        assert other.request("DELETE", FILE).status_code in REFUSED
    assert anonymous_gg.request("GET", READ).status_code in REFUSED
    assert anonymous_gg.request("GET", FILE).status_code in REFUSED
    assert dev_gg.get(SETTINGS) == settings


@pytest.mark.parametrize("wrong", [
    {"level": 0}, {"level": 6}, {"serial_level": 6}, {"file_level": 6}, {"syslog_level": -1}, {"syslog_level": 6}, {"guest_level": 6},
    {"syslog_port": 0}, {"syslog_port": 70000}, {"syslog_level": INFO, "syslog_host": ""},
    {"syslog_host": "two words"},
])
def test_wrong_values_are_refused(dev_gg, log_settings, wrong):
    before = dev_gg.get(SETTINGS)
    answer = dev_gg.request("POST", SETTINGS, json=dict(writable(before), **wrong))
    assert answer.status_code == 400, "accepted: %s" % wrong
    assert dev_gg.get(SETTINGS) == before


def test_no_level_above_the_one_the_firmware_was_built_with(dev_gg, log_settings):
    """A firmware built with a lower CORE_DEBUG_LEVEL has no lines above it: `max_level` says so, the page
    offers the levels up to it, and a higher level that is sent all the same is stored as the highest."""
    built = dev_gg.get(SETTINGS)["max_level"]
    assert ERROR <= built <= VERBOSE
    answer = dev_gg.request("POST", SETTINGS, json=dict(writable(dev_gg.get(SETTINGS)), level=VERBOSE,
                                                         serial_level=VERBOSE, guest_level=VERBOSE))
    assert answer.status_code == 200
    stored = dev_gg.get(SETTINGS)
    assert (stored["level"], stored["serial_level"], stored["guest_level"]) == (built, built, built)
    assert dev_gg.get(STATUS)["level"] == built
    assert dev_gg.get(READ)["allowed"] == built, "an administrator reads up to the level the firmware has"


def test_saved_settings_are_read_back_and_applied(dev_gg, log_settings):
    log_settings(level=DEBUG, serial_level=WARNING, guest_level=ERROR)
    saved = dev_gg.get(SETTINGS)
    assert (saved["level"], saved["serial_level"], saved["guest_level"]) == (DEBUG, WARNING, ERROR)
    assert dev_gg.get(STATUS)["level"] == DEBUG


# --- reading ------------------------------------------------------------------------------------------------

def test_lines_are_numbered_and_read_in_pieces(dev_gg, log_settings):
    log_settings(level=DEBUG)
    for n in range(3):
        provoke(dev_gg, "pieces-%d" % n)
    lines, last = read_after(dev_gg, 0)
    assert lines, "the buffer is empty"
    numbers = [line[0] for line in lines]
    assert numbers == sorted(set(numbers)), "numbers repeat or are out of order"
    for number, ms, level, text in lines:
        assert ERROR <= level <= VERBOSE and isinstance(ms, int) and text
    assert last >= numbers[-1]
    # From a number on: only what came after it
    middle = numbers[len(numbers) // 2]
    later, _ = read_after(dev_gg, middle)
    assert later and all(line[0] > middle for line in later)
    # A number from a run before (higher than any of this one) starts from the oldest line
    again = dev_gg.get(READ, params={"after": 4000000000})
    assert again["lines"] and again["lines"][0][0] <= numbers[-1]


def test_the_level_takes_effect_at_once_and_for_the_libraries(dev_gg, log_settings):
    log_settings(level=INFO)
    time.sleep(1)
    start = position(dev_gg)
    provoke(dev_gg, "at-info")
    time.sleep(1)
    lines, _ = read_after(dev_gg, start)
    assert not [line for line in lines if line[2] > INFO], "lines above the level"
    assert not [line for line in lines if "at-info" in line[3]]

    log_settings(level=DEBUG)
    provoke(dev_gg, "at-debug")
    found = wait_for(lambda: [line for line in read_after(dev_gg, start)[0] if "at-debug" in line[3]])
    assert found, "at debug level the HTTP server did not log the request"
    assert found[0][2] == DEBUG and found[0][3].startswith("httpd"), found[0]

    log_settings(level=INFO)
    time.sleep(1)
    start = position(dev_gg)
    provoke(dev_gg, "at-info-again")
    time.sleep(1)
    assert not [line for line in read_after(dev_gg, start)[0] if line[2] > INFO]


def pieces(secret, size=12):
    """Every run of `size` characters of the secret: a piece of a token is as good as lost, too."""
    return {secret[i:i + size] for i in range(len(secret) - size + 1)}


def test_access_tokens_never_reach_the_log(dev_gg, log_settings):
    """The HTTP server logs addresses and headers at debug level - with a token in them, if there is one. It
    logs them in the pieces it reads them in (128 bytes), so a token is looked for in pieces here: its end,
    cut off from "Bearer " or "access_token=" by the end of a piece, was in the log."""
    token = dev_gg.session.headers["Authorization"].split(" ", 1)[1]
    made_up = "gg-test.not-a-token." + "".join("0123456789abcdefghijklmnopqrstuvwxyz"[(i * 7) % 36] for i in range(300))
    in_a_header = "gg-test-header-" + "".join("zyxwvutsrqponmlkjihgfedcba9876543210"[(i * 5) % 36] for i in range(200))
    in_a_body = "gg-test-body-0123456789"
    log_settings(level=VERBOSE)
    start = position(dev_gg)
    # No padding between requests: wherever the pieces end, the tokens lie across the ends differently
    for padding in ("", "x" * 37, "x" * 71, "x" * 109):
        dev_gg.request("GET", "/rest/features", params={"gg-test": "masked" + padding, "access_token": made_up},
                       headers={"X-GG-Test": in_a_header})
    # A body nobody reads (no such address): the HTTP server dumps what it throws away
    dev_gg.request("POST", "/rest/gg-test-no-such-address", data=in_a_body.encode() * 4,
                   headers={"Content-Type": "text/plain"})
    found = wait_for(lambda: [line[3] for line in read_after(dev_gg, start)[0] if "masked" in line[3]])
    time.sleep(1)
    log_settings(level=INFO)
    everything = [line[3] for line in read_after(dev_gg, 0)[0]]
    assert found, "the request was not logged at all - nothing was tested"
    assert any("access_token=***" in text for text in found), "the address was logged without its token replaced"
    log = "\n".join(everything)
    assert not [piece for piece in pieces(made_up) if piece in log], "a token in an address is in the log"
    assert not [piece for piece in pieces(token) if piece in log], "the token of the session is in the log"
    assert not [piece for piece in pieces(in_a_header) if piece in log], "the value of a header is in the log"
    assert not [text for text in everything if "eyJ" in text and text.count(".") >= 2 and "***" not in text]
    # What is kept: the names of the headers, and that there was a value
    assert any("processing field = X-GG-Test" in text for text in everything) or \
        any("processing field = " in text for text in everything)
    assert any(text.endswith("processing value = ***") for text in everything)
    dumped = " ".join("%02x" % byte for byte in in_a_body.encode()[:8])
    assert dumped not in log, "the body of a refused request is in the log"


def test_guests_read_up_to_their_level(dev_gg, guest_gg, log_settings):
    log_settings(level=DEBUG, guest_level=WARNING)
    provoke(dev_gg, "for-guests")
    time.sleep(1)
    answer = guest_gg.get(READ, params={"after": 0})
    assert answer["allowed"] == WARNING and answer["level"] == DEBUG
    lines, _ = read_after(guest_gg, 0)
    assert not [line for line in lines if line[2] > WARNING], "a guest read lines above the guest level"
    assert [line for line in read_after(dev_gg, 0)[0] if line[2] == DEBUG], "an administrator reads all of them"
    assert dev_gg.get(READ)["allowed"] == VERBOSE

    log_settings(guest_level=0)
    answer = guest_gg.get(READ, params={"after": 0})
    assert answer["allowed"] == 0 and answer["lines"] == []
    assert guest_gg.request("GET", FILE).status_code == 403


# --- events -------------------------------------------------------------------------------------------------

def lines_of(stream, name, since=0.0):
    return [line for event in stream.since(since, name) for line in event.data["lines"]]


def test_new_lines_come_as_events(dev_gg, guest_gg, log_settings):
    log_settings(level=DEBUG, guest_level=INFO)
    with EventStream(dev_gg, "log") as admin, EventStream(guest_gg, "log", "log-guest") as guest:
        time.sleep(1)
        provoke(dev_gg, "as-event")
        assert admin.wait("log", lambda data: any("as-event" in line[3] for line in data["lines"])), \
            "the administrator did not get the line"
        event = admin.since(0, "log")[-1].data
        assert set(event) == {"prev", "last", "now", "lines"}
        assert event["prev"] < event["lines"][0][0] <= event["lines"][-1][0] <= event["last"]
        # Events follow each other without a gap
        events = [e.data for e in admin.since(0, "log")]
        for earlier, later in zip(events, events[1:]):
            assert later["prev"] == earlier["last"]

        # Something a guest may read: a client that connects to the events is logged at info level
        t = time.time()
        with EventStream(dev_gg, "log"):
            time.sleep(0.5)
        assert wait_for(lambda: lines_of(guest, "log-guest", t)), "the guest got no line"
        assert not guest.since(0, "log"), "a guest got the event of the administrators"
        assert not [line for line in lines_of(guest, "log-guest") if line[2] > INFO]


def test_the_state_of_the_outputs_comes_as_an_event(dev_gg, guest_gg):
    """The Log page does not ask for it over HTTP: at debug level every request is some eighty lines."""
    with EventStream(dev_gg, "log-status") as admin, EventStream(guest_gg, "log-status") as guest:
        event = admin.wait("log-status", timeout=10)
        assert event, "no event within ten seconds"
        assert set(event.data) == set(dev_gg.get(STATUS))
        assert not guest.since(0, "log-status"), "a guest got the state of the outputs"


def test_the_log_does_not_feed_itself(dev_gg, log_settings):
    """Sending lines to a page must not produce lines: with a reader connected and nothing else going on,
    the buffer gets about as many lines as without."""
    log_settings(level=VERBOSE)

    def lines_in(seconds):
        start = position(dev_gg)
        time.sleep(seconds)
        return position(dev_gg) - start

    alone = lines_in(10)
    with EventStream(dev_gg, "log") as stream:
        time.sleep(2)
        watched = lines_in(10)
        assert stream.since(0, "log"), "no event at verbose level"
    log_settings(level=INFO)
    # The two status requests of lines_in() are logged as well, in both cases
    assert watched < alone * 1.5 + 200, "with a reader: %d lines in 10 s, without: %d" % (watched, alone)


# --- files --------------------------------------------------------------------------------------------------

def test_files_take_lines_and_are_downloaded_and_deleted(dev_gg, guest_gg, log_settings):
    had = dev_gg.get(STATUS)["file"]
    if had["files"]:
        pytest.skip("Dev-GG holds %d log files and this test deletes all of them - delete them yourself "
                    "(System > Log) to have it run" % had["files"])
    try:
        log_settings(level=DEBUG, file_level=DEBUG, guest_level=WARNING)
        provoke(dev_gg, "into-the-file")
        # Written when a block is full or after 10 s at the latest
        assert wait_for(lambda: dev_gg.get(STATUS)["file"]["bytes"] > had["bytes"], timeout=30), "nothing written"
        text = dev_gg.request("GET", FILE).text
        lines = text.splitlines()
        assert [line for line in lines if "into-the-file" in line], "the line is not in the download"
        wrong = [line for line in lines if not FILE_LINE.match(line)]
        assert not wrong, "lines in another format: %s" % wrong[:3]
        assert [line for line in lines if line.startswith("D ")]

        as_guest = guest_gg.request("GET", FILE)
        assert as_guest.status_code == 200
        assert not [line for line in as_guest.text.splitlines() if line[:1] in "IDV"], \
            "the download of a guest holds lines above the guest level"

        # The files take every level. At verbose a client of the event stream makes the application log
        # verbose lines (the frame it sent, the event it gets).
        log_settings(level=VERBOSE, file_level=VERBOSE)
        with EventStream(dev_gg, "analytics"):
            time.sleep(3)
        log_settings(level=DEBUG, file_level=DEBUG)
        assert wait_for(lambda: [line for line in dev_gg.request("GET", FILE).text.splitlines()
                                 if line.startswith("V ")], timeout=30), "no verbose line in the files"
        status = dev_gg.get(STATUS)["file"]
        assert status["bytes"] <= status["max_bytes"] + 8192 and status["dropped"] == had["dropped"]
    finally:
        log_settings(file_level=0)
        time.sleep(1)
        assert dev_gg.request("DELETE", FILE).status_code == 200
    after = dev_gg.get(STATUS)["file"]
    assert (after["files"], after["bytes"]) == (0, 0)
    assert wait_for(lambda: dev_gg.get(STATUS)["file"]["dropped"] == 0, timeout=5), \
        "lines missing in files that are deleted are still counted"
    assert "into-the-file" not in dev_gg.request("GET", FILE).text


def counted(text):
    """Lines, errors and warnings of a downloaded log."""
    lines = text.splitlines()
    return len(lines), sum(line.startswith("E (") for line in lines), sum(line.startswith("W (") for line in lines)


def test_lines_in_the_files_are_counted_also_after_a_restart(dev_gg, log_settings):
    """The status tells how many lines the files hold, how many of them are errors and warnings, and since
    when. After a restart the gateway counts what it finds, in the background: the numbers are missing until
    it is done, then they are those of the download."""
    if dev_gg.get(STATUS)["file"]["files"]:
        pytest.skip("Dev-GG holds log files and this test deletes all of them - delete them yourself "
                    "(System > Log) to have it run")
    try:
        log_settings(level=DEBUG, file_level=DEBUG)  # the idle gateway logs nothing at info
        provoke(dev_gg, "counted")
        dev_gg.request("GET", "/gg-test-no-such-page")  # the web server warns: no handler for this address
        assert wait_for(lambda: dev_gg.get(STATUS)["file"].get("lines", 0) > 0, timeout=30), "no line counted"
        status = dev_gg.get(STATUS)["file"]
        assert status["rotating"] is False
        assert re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}$|\+\d+\.\d{3}$", status["since"]), status["since"]
        assert status["lines"] <= len(dev_gg.request("GET", FILE).text.splitlines())

        log_settings(level=INFO, file_level=0)  # nothing is added from here on - what is not written yet still is
        time.sleep(12)
        before = dev_gg.get(STATUS)["file"]
        assert (before["lines"], before["errors"], before["warnings"]) == counted(dev_gg.request("GET", FILE).text)
        assert before["warnings"] > 0, "the warning of the web server is not among the stored lines"
        dev_gg.restart()
        assert wait_for(lambda: "lines" in dev_gg.get(STATUS)["file"], timeout=60), "the files are not counted"
        after = dev_gg.get(STATUS)["file"]
        for key in ("lines", "errors", "warnings", "bytes", "since"):
            assert after[key] == before[key], key
    finally:
        log_settings(file_level=0)
        assert dev_gg.request("DELETE", FILE).status_code == 200
    gone = dev_gg.get(STATUS)["file"]
    assert (gone["lines"], gone["errors"], gone["warnings"], gone["since"], gone["rotating"]) == (0, 0, 0, "", False)


FILES_MOST, FILE_BYTES, BLOCK_BYTES, KEEP_FREE = 8, 64 * 1024, 8192, 192 * 1024
MISSING_NOTE = "lines are missing here"


def files_settle(gateway, quiet=12, timeout=120):
    """Wait until the files did not grow for `quiet` seconds: a block is written after 10 s at the latest."""
    end = time.time() + timeout
    size, since = gateway.get(STATUS)["file"]["bytes"], time.time()
    while time.time() - since < quiet:
        assert time.time() < end, "the files still grow"
        time.sleep(1)
        now = gateway.get(STATUS)["file"]["bytes"]
        if now != size:
            size, since = now, time.time()


def test_full_files_make_room_for_new_lines_by_dropping_the_oldest(dev_gg, log_settings):
    """The files hold 512 KB at most, in files of 64 KB, and leave 192 KB of the file system free. Once they are
    full, the oldest file goes for each new one: the newest lines are kept. The counts, the time of the oldest
    line and the download follow."""
    if dev_gg.get(STATUS)["file"]["files"]:
        pytest.skip("Dev-GG holds log files and this test deletes all of them - delete them yourself "
                    "(System > Log) to have it run")
    padding = "x" * 120  # longer lines: the files fill sooner
    written = 0
    system = dev_gg.system_status()
    free_before = system["fs_total"] - system["fs_used"]
    try:
        log_settings(level=VERBOSE, file_level=VERBOSE)
        provoke(dev_gg, "rotation-first-" + padding)
        assert wait_for(lambda: dev_gg.get(STATUS)["file"]["bytes"] > 0, timeout=30), "nothing written"
        first_since = dev_gg.get(STATUS)["file"]["since"]
        since_changes = 0
        last_since = first_since
        end = time.time() + 900
        while since_changes < 2:  # two files dropped
            assert time.time() < end, "the files did not fill within 15 minutes: %s" % dev_gg.get(STATUS)["file"]
            for _ in range(10):
                provoke(dev_gg, "rotation-%05d-%s" % (written, padding))
                written += 1
            status = dev_gg.get(STATUS)["file"]
            system = dev_gg.system_status()
            assert status["files"] <= FILES_MOST, status
            assert status["bytes"] <= FILES_MOST * (FILE_BYTES + BLOCK_BYTES), status
            # Checked when a file is begun: the file that is written may use up to one file of it
            free = system["fs_total"] - system["fs_used"]
            assert free >= min(free_before, KEEP_FREE) - FILE_BYTES - BLOCK_BYTES, (free_before, free)
            if status["since"] != last_since:
                since_changes += 1
                last_since = status["since"]
        # The requests come faster than the flash takes their lines: the files leave lines out then and say so.
        # Lines still wait when the files are switched off now: all logged up to here are written all the same.
        provoke(dev_gg, "rotation-last-" + padding)
        log_settings(level=INFO, file_level=0)
        files_settle(dev_gg)
        status = dev_gg.get(STATUS)["file"]
        download = dev_gg.request("GET", FILE)
        text = download.text
        # Lines left out at the very end were told with the last line, not with the next one that is written
        log_settings(level=DEBUG, file_level=DEBUG)
        provoke(dev_gg, "rotation-after-")
        log_settings(level=INFO, file_level=0)
        files_settle(dev_gg)
        later = dev_gg.request("GET", FILE).text.splitlines()
    finally:
        log_settings(file_level=0)
        time.sleep(1)
        assert dev_gg.request("DELETE", FILE).status_code == 200
    assert status["rotating"] is True
    assert status["bytes"] == len(download.content), "the status counts what the download has"
    assert (status["lines"], status["errors"], status["warnings"]) == counted(text), "counts of dropped files are gone"
    lines = text.splitlines()
    assert lines[0].startswith("%s (%s) " % (lines[0][0], status["since"])), "the oldest line is the first one"
    assert "rotation-first-" not in text, "the oldest lines went"
    assert "rotation-last-" in text, "the newest line is kept"
    wrong = [line for line in lines if not FILE_LINE.match(line)]
    assert not wrong, "lines in another format: %s" % wrong[:3]
    assert lines[-1] in later and [line for line in later if "rotation-after-" in line]
    added = later[len(later) - later[::-1].index(lines[-1]):]
    assert [line for line in added if "rotation-after-" in line], "the line written after the pause follows"
    assert not [line for line in added if MISSING_NOTE in line], "lines left out at the end of the flood are told late"


def test_files_deleted_right_after_they_are_switched_off_stay_deleted(dev_gg, log_settings):
    """Lines that still wait when the files are switched off are written - but not into a new file once the
    files were deleted."""
    if dev_gg.get(STATUS)["file"]["files"]:
        pytest.skip("Dev-GG holds log files and this test deletes all of them - delete them yourself "
                    "(System > Log) to have it run")
    try:
        log_settings(level=VERBOSE, file_level=VERBOSE)
        for number in range(150):
            provoke(dev_gg, "deleted-%03d-%s" % (number, "x" * 120))
    finally:
        log_settings(level=INFO, file_level=0)
        assert dev_gg.request("DELETE", FILE).status_code == 200
    time.sleep(15)  # a block is written after 10 s at the latest
    after = dev_gg.get(STATUS)["file"]
    assert (after["files"], after["bytes"], after["dropped"]) == (0, 0, 0)
    assert dev_gg.request("GET", FILE).text == ""


# --- syslog -------------------------------------------------------------------------------------------------

class SyslogServer:
    """A UDP socket of this PC that takes the lines of the gateway."""

    def __init__(self, gateway):
        self.gateway_host = urlsplit(gateway.base).hostname
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect((self.gateway_host, 9))
        self.address = probe.getsockname()[0]
        probe.close()
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)  # holds what comes while nobody reads
        self.socket.bind((self.address, 0))
        self.socket.settimeout(1)
        self.port = self.socket.getsockname()[1]
        self.received = []

    def receive(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            try:
                data, sender = self.socket.recvfrom(2048)
            except socket.timeout:
                continue
            if sender[0] == self.gateway_host:
                self.received.append(data.decode("utf-8"))

    def close(self):
        self.socket.close()


def test_lines_are_sent_to_a_syslog_server(dev_gg, log_settings):
    server = SyslogServer(dev_gg)
    own_address, port, received = server.address, server.port, server.received
    try:
        sent_before = dev_gg.get(STATUS)["syslog"]["sent"]
        log_settings(level=DEBUG, syslog_level=DEBUG, syslog_host=own_address, syslog_port=port)
        server.receive(3)
        provoke(dev_gg, "to-syslog")
        server.receive(5)
        status = dev_gg.get(STATUS)["syslog"]
    finally:
        log_settings(syslog_level=0)
        server.close()
    assert status["address"] == own_address
    assert status["sent"] > sent_before, "the gateway sent nothing"
    if not received:
        pytest.skip("the gateway sent %d lines but none arrived - does a firewall of this PC block UDP port %d?"
                    % (status["sent"] - sent_before, port))
    # RFC 5424: <priority>1 time host application - - - message; facility local0 (16), severity 3 to 7
    form = re.compile(r"^<(1[3-9]\d)>1 (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z|-) (\S+) (\S+) - - - (.+)$", re.S)
    wrong = [message for message in received if not form.match(message)]
    assert not wrong, "not in the syslog format: %s" % wrong[:3]
    assert {int(form.match(m).group(1)) - 128 for m in received} <= {3, 4, 6, 7}
    assert [m for m in received if "to-syslog" in m and m.startswith("<135>")], "the debug line did not arrive"


def test_lines_of_the_start_reach_the_syslog_server(dev_gg, log_settings):
    """What the gateway logs before its network is there waits for it: the server gets the log of a start from
    its first line - and with it the lines of the run before that a crash ended, which are logged first of all.
    None of them is counted as not sent."""
    server = SyslogServer(dev_gg)
    try:
        log_settings(level=INFO, syslog_level=INFO, syslog_host=server.address, syslog_port=server.port)
        time.sleep(1)
        dev_gg.restart()
        server.receive(8)
        status = dev_gg.get(STATUS)["syslog"]
        lines, _ = read_after(dev_gg, 0)
    finally:
        log_settings(syslog_level=0)
        server.close()
    assert lines and lines[0][0] == 1, "the log of the gateway starts with its first line"
    with_address = next((i for i, line in enumerate(lines) if "sta ip:" in line[3]), None)
    assert with_address, "the line about the address of the gateway was not found: which lines came before the network?"
    before_network = [line[3] for line in lines[:with_address]]
    assert len(before_network) > 20, "a start logs more than %d lines before the network is there" % len(before_network)
    assert status["address"] == server.address
    assert status["dropped"] == 0, "%d lines were not sent" % status["dropped"]
    assert status["sent"] >= len(before_network)
    if not server.received:
        pytest.skip("the gateway sent %d lines but none arrived - does a firewall of this PC block UDP port %d?"
                    % (status["sent"], server.port))
    assert not [m for m in server.received if MISSING_NOTE in m], "no line was left out: the server is told of none"
    missing = [text for text in before_network if not any(message.endswith(text) for message in server.received)]
    # UDP: a datagram may get lost on the way, the lines of a start must not
    assert len(missing) <= 2, "%d of the %d lines logged before the network was there did not arrive: %s" % (
        len(missing), len(before_network), missing[:5])


def test_a_syslog_server_that_is_not_found_holds_up_nothing(dev_gg, log_settings):
    """A server name that does not resolve: nothing is sent, while the gateway answers as before and the other
    outputs go on - also when the name is looked up again after 30 s. The lines wait: a server that is set then
    gets those the log still holds, and the new ones at once."""
    server = SyslogServer(dev_gg)
    try:
        before = dev_gg.get(STATUS)["syslog"]
        log_settings(level=DEBUG, syslog_level=DEBUG, syslog_host="gg-test-no-such-server.invalid", syslog_port=514)
        slowest, sent = 0.0, []
        with EventStream(dev_gg, "log") as stream:
            time.sleep(1)
            end = time.time() + 40  # the name is looked up again after 30 s
            while time.time() < end:
                marker = "no-server-%03d-" % len(sent)
                t = time.time()
                provoke(dev_gg, marker)
                slowest = max(slowest, time.time() - t)
                sent.append(marker)
                time.sleep(1)
            wait_for(lambda: any(sent[-1] in line[3] for line in lines_of(stream, "log")), timeout=10)
            texts = [line[3] for line in lines_of(stream, "log")]
        status = dev_gg.get(STATUS)["syslog"]
        assert status["address"] == "", "a name that does not resolve has no address"
        assert status["sent"] == before["sent"], "nothing was sent"
        assert slowest < 2, "a request took %.1f s" % slowest
        missing = [marker for marker in sent if not any(marker in text for text in texts)]
        assert not missing, "lines missing in the events: %s" % missing[:5]

        log_settings(syslog_host=server.address, syslog_port=server.port)
        provoke(dev_gg, "server-found")
        server.receive(5)
        assert dev_gg.get(STATUS)["syslog"]["address"] == server.address
        if not server.received:
            pytest.skip("the gateway sent lines but none arrived - does a firewall of this PC block UDP port %d?"
                        % server.port)
        assert [m for m in server.received if "server-found" in m], "the server set afterwards got no line"
        waited = [marker for marker in sent[-5:] if not any(marker in m for m in server.received)]
        assert not waited, "lines logged while no server was found did not reach the one set afterwards: %s" % waited
    finally:
        log_settings(syslog_level=0)
        server.close()


def test_the_syslog_server_is_told_where_lines_are_missing(dev_gg, log_settings):
    """Lines the log has to give up while they wait for the server are counted as not sent, and the server gets
    a line of its own where they are missing - as the log files and the serial port do. The lines the log still
    holds follow it."""
    server = SyslogServer(dev_gg)
    padding = "x" * 120  # longer lines: the log is full sooner
    try:
        log_settings(level=DEBUG, syslog_level=DEBUG, syslog_host="gg-test-no-such-server.invalid", syslog_port=514)
        time.sleep(1)
        before = dev_gg.get(STATUS)
        requests, end = 0, time.time() + 180
        # until the log gave up 100 lines and more that were logged after the server was set
        while dev_gg.get(READ, params={"after": 0})["lines"][0][0] < before["newest"] + 100:
            assert time.time() < end, "the log did not get full within 3 minutes"
            for _ in range(10):
                provoke(dev_gg, "gap-%04d-%s" % (requests, padding))
                requests += 1
        provoke(dev_gg, "gap-last-")
        waiting = dev_gg.get(STATUS)["syslog"]
        log_settings(level=INFO, syslog_host=server.address, syslog_port=server.port)
        server.receive(10)
        status = dev_gg.get(STATUS)["syslog"]
    finally:
        log_settings(syslog_level=0)
        server.close()
    received = server.received
    assert waiting["sent"] == before["syslog"]["sent"], "nothing was sent while no server was found"
    not_sent = status["dropped"] - before["syslog"]["dropped"]
    assert not_sent >= 100, "the lines the log gave up are counted as not sent: %s" % status
    if not received:
        pytest.skip("the gateway sent %d lines but none arrived - does a firewall of this PC block UDP port %d?"
                    % (status["sent"] - waiting["sent"], server.port))
    notes = [i for i, message in enumerate(received) if MISSING_NOTE in message]
    assert notes, "the server was not told that lines are missing; it got %d lines" % len(received)
    assert notes[0] == 0, "the note comes where the lines are missing: before the lines that follow them"
    assert all(received[i].startswith("<132>") for i in notes), "the note is a warning"
    told = sum(int(count) for i in notes for count in re.findall(r": (\d+) lines are missing here", received[i]))
    assert told == not_sent, "the server was told of %d missing lines, %d were not sent" % (told, not_sent)
    last = [i for i, message in enumerate(received) if "gap-last-" in message]
    assert last and last[0] > notes[0], "the lines the log still held follow the note"
    assert status["sent"] - waiting["sent"] >= len(received) - len(notes) > 0


# --- lines about connections --------------------------------------------------------------------------------

def leave(stream, how):
    """End the connection of an event stream from the client's side."""
    stream._stop.set()
    stream._thread.join(3)
    sock = stream._ws.sock
    if how == "goodbye":       # close frame, then the connection - what a page does that is closed
        stream._ws.close()
    elif how == "hang up":     # the connection ends without a word
        sock.close()
    else:                      # "cut": the connection is reset
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, bytes([1, 0, 0, 0]))
        sock.close()


@pytest.mark.parametrize("how", ["goodbye", "hang up", "cut"])
def test_a_client_that_left_is_logged_with_its_address_and_as_no_error(dev_gg, log_settings, how):
    """A page that is closed or loaded again ends its connection itself. That is no error of the gateway, and
    the line about it names the client: up to 1.7.0 the address was asked for when the connection was gone
    already - "Error getting client IP" as an error, and "ws[0.0.0.0][47] disconnect"."""
    log_settings(level=INFO)
    start = position(dev_gg)
    stream = EventStream(dev_gg, "rssi")
    own = stream._ws.sock.getsockname()[0]
    came = re.compile(r"ws\[%s\]\[(\d+)\] connect$" % re.escape(own))

    def texts():
        return [line[3] for line in read_after(dev_gg, start)[0]]

    def sockets():
        return {m.group(1) for m in map(came.search, texts()) if m}

    try:
        mine = wait_for(sockets, timeout=10)
        assert mine, "no line about the new connection from %s" % own
    finally:
        leave(stream, how)

    def gone():
        return [t for t in texts() if re.search(r"ws\[[^\]]*\]\[(%s)\] disconnect$" % "|".join(mine), t)]

    left = wait_for(gone, timeout=15)
    assert left, "no line about the connection that ended"
    assert all("ws[%s][" % own in t for t in left), left
    assert not [t for t in texts() if "Error getting client IP" in t]
