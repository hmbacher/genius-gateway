"""Acoustic readout in the browser: the web interface listens to a smoke detector over the microphone,
decodes what it tells about itself and offers it as a new smoke detector.

The browser of the test gets a WAV file as its microphone - the twelve files of tests/wav, each a made-up
smoke detector with other values (see tests/wav/README.md). The page is opened through an HTTPS address in
front of Dev-GG (bench/tls.py), because the web interface offers the readout only over HTTPS.

Nothing is stored: the request that would save the smoke detector is answered by the test, which compares
what the page sent with what the file holds. Every other request that would change something on Dev-GG
is cut off and counted. Where a readout has to meet a smoke detector the gateway already has, the page is
given a list with a made-up one - the gateway itself never holds it.
"""
import datetime
import json
import os
import time
from urllib.parse import urlparse

import pytest

from bench.env import REPO_ROOT
from bench.tls import TlsFront
from bench.webui import made_up_release_check, redact

pytestmark = [pytest.mark.ui, pytest.mark.slow]

WAV_DIR = os.path.join(REPO_ROOT, "tests", "wav")
LOCATION = "Regression Readout"
ACOUSTIC, GENIUS_PLUS_X, FM_BASIS, FM_BASIS_X = 3, 3, 1, 4
NEVER = 0xFFFF
DECODED = "Data received successfully!"
# what the test chooses in the editor for the old radio module, whose readout does not tell its line
ROTARY = ("C", 3)
OLD_MODULE = "sd-genius-plus-x-fm-basis.wav"
# How often "Retry" is clicked after a readout that failed. None: the test browser puts silence into the
# sound of its microphone now and then, which the decoder has to take out again (two retries were allowed
# as long as it did not - about every fifth attempt failed then).
RETRIES = 0


def wav(sn, age, selftest, radio=FM_BASIS_X, radio_sn=0, line=(0, None, None), status=0, alarms=(0, 0), last_alarm=NEVER,
        warranty=0, state_mask=0, interference=0.0, faults=()):
    """What a file holds. `status` is the device status byte: bit 0 battery low, 1 device fault, 2 radio
    network fault, 3-6 drift state, 7 dirt forecast negative. `line`: (ID, letter, number)."""
    return {"sn": sn, "age": age, "selftest": selftest, "radio": radio, "radio_sn": radio_sn, "line": line,
            "status": status, "alarms": alarms, "last_alarm": last_alarm, "warranty": warranty,
            "state_mask": state_mask, "interference": interference, "faults": list(faults)}


FILES = {
    "sd-complete-healthy.wav": wav(0x12A10000, 730, 700, radio_sn=0xAB009900, line=(2, "B", 2), interference=0.8),
    "sd-battery-low.wav": wav(0x12A10001, 1460, 1400, radio_sn=0xAB001001, line=(1, "A", 1), status=0x01,
                              interference=1.2, faults=["Battery low"]),
    "sd-device-fault.wav": wav(0x12A10002, 730, 700, radio_sn=0xAB001002, line=(1, "A", 2), status=0x02,
                               interference=0.9, faults=["Device fault"]),
    "sd-battery-low-and-device-fault.wav": wav(0x12A10003, 1825, 1800, radio_sn=0xAB001003, line=(2, "B", 1),
                                               status=0x03, alarms=(1, 0), interference=1.5,
                                               faults=["Battery low", "Device fault"]),
    "sd-drift-warning.wav": wav(0x12A10004, 900, 870, radio_sn=0xAB001004, line=(2, "B", 3), status=0x10,
                                interference=0.6, faults=["Drift warning (state 2)"]),
    "sd-drift-defect.wav": wav(0x12A10005, 1280, 1250, radio_sn=0xAB001005, line=(3, "C", 1), status=0x20,
                               interference=1.1, faults=["Drift defect (state 4)"]),
    "sd-dirt-forecast-negative.wav": wav(0x12A10006, 1095, 1060, radio_sn=0xAB001006, line=(3, "C", 2), status=0x80,
                                         interference=0.7, faults=["Dirt forecast negative"]),
    "sd-warranty-voided.wav": wav(0x12A10007, 2920, 2880, radio_sn=0xAB001007, line=(4, "D", 1), alarms=(18, 0),
                                  last_alarm=2555, warranty=0x0044, interference=2.0, faults=["Warranty flag(s) set"]),
    "sd-multiple-faults-with-radio.wav": wav(0x12A10008, 1460, 1450, radio_sn=0xAB001234, line=(1, "A", 1),
                                             status=0x07, alarms=(3, 1), last_alarm=1400, state_mask=0x01,
                                             interference=3.2,
                                             faults=["Battery low", "Device fault", "Radio network fault"]),
    "sd-no-line-id.wav": wav(0x12A1000A, 730, 700, radio_sn=0xAB00100A, line=(0, "A", 0), interference=0.5),
    "sd-no-radio.wav": wav(0x12A1000B, 730, 700, radio=0),
    # an old radio module: the file carries a line byte (F.7) that means nothing
    "sd-genius-plus-x-fm-basis.wav": wav(0x12A1000C, 365, 330, radio=FM_BASIS, radio_sn=0xAB00100C, interference=0.4),
}

INPUTS = """() => Object.fromEntries([...document.querySelectorAll('[role=dialog] input, [role=dialog] select')]
    .map(e => [e.id, { value: e.value, locked: e.disabled || e.readOnly }]))"""
BUTTONS = "() => [...document.querySelectorAll('[role=dialog] button')].map(b => b.innerText.trim())"


def test_every_file_has_its_expectation():
    assert sorted(f for f in os.listdir(WAV_DIR) if f.endswith(".wav")) == sorted(FILES)


@pytest.fixture(scope="module")
def front(dev_gg):
    """Dev-GG behind an HTTPS address of this computer."""
    target = urlparse(dev_gg.base)
    with TlsFront(target.hostname, target.port or 80) as tls:
        yield tls


def read_out(playwright, front, name, credentials, existing=None, rotary=ROTARY):
    """Open the smoke detector page with the file as microphone, read it out, add what was read. Returns
    what the page showed and what it sent. `existing`: smoke detectors the page is told the gateway has."""
    path = os.path.join(WAV_DIR, name)
    assert os.path.isfile(path), path  # the browser would play its test tone instead, without a word
    seen = {"name": name, "statuses": [], "sent": [], "cut off": [], "errors": [], "follow-ups": [], "retries": 0}
    browser = playwright.chromium.launch(headless=True, args=[
        "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
        "--use-file-for-fake-audio-capture=" + path])
    try:
        context = browser.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 1300})
        page = context.new_page()
        page.on("pageerror", lambda e: seen["errors"].append(redact(e.message)[:300]))

        def requests_to_the_gateway(route):
            request = route.request
            path_ = request.url.split("/rest/", 1)[1]
            if path_.startswith("github-release"):
                return made_up_release_check(route)  # GitHub's 60 requests an hour are not for these pages
            if request.method == "GET" and path_ == "gateway-devices" and existing is not None:
                return route.fulfill(json={"devices": existing, "isAlarming": False})
            if request.method == "GET" or path_ == "signIn":
                return route.continue_()
            if request.method == "PUT" and path_ == "gateway-devices/device":
                seen["sent"].append(json.loads(request.post_data))
                return route.fulfill(json=seen["sent"][-1])  # "saved" - on the page only
            seen["cut off"].append("%s /rest/%s" % (request.method, path_))
            route.abort()
        page.route("**/rest/**", requests_to_the_gateway)

        page.goto(front.url + "/", wait_until="domcontentloaded")
        page.wait_for_selector("input[type=password]", timeout=60000)
        page.locator("input#user").fill(credentials[0])
        page.locator("input#pwd").fill(credentials[1])
        page.get_by_role("button", name="Login").click()
        page.wait_for_selector("[data-condition], .alert:has-text('No Genius devices set up yet')", timeout=60000)
        page.goto(front.url + "/gateway/smoke-detectors", wait_until="domcontentloaded")
        listen = page.locator("button[aria-label='Add smoke detector via acoustic detection']")
        listen.wait_for(timeout=60000)
        page.wait_for_timeout(1500)
        listen.click()

        status = page.locator("[role=dialog] [role=status]")
        status.wait_for(timeout=10000)
        end = time.time() + 75
        while time.time() < end:
            text = status.inner_text().strip()
            if not seen["statuses"] or seen["statuses"][-1] != text:
                seen["statuses"].append(text)
            if text == DECODED:
                break
            retry = page.locator("[role=dialog] button:has-text('Retry')")
            if retry.count():
                # the dialog offers another try after a readout that failed
                if seen["retries"] == RETRIES:
                    break
                seen["retries"] += 1
                retry.click()
            page.wait_for_timeout(100)
        if seen["statuses"][-1] != DECODED:
            return seen
        seen["summary"] = " ".join(page.locator("[role=dialog]").inner_text().split())
        seen["read at"] = datetime.datetime.now(datetime.timezone.utc)

        page.get_by_role("button", name="Continue").click()
        page.wait_for_timeout(1500)
        # a smoke detector or radio module the gateway already has: the page asks first
        buttons = page.evaluate(BUTTONS)
        answer = next((b for b in ("Update", "Replace") if b in buttons), None)
        if answer and "Cancel" in buttons:
            seen["question"] = " ".join(page.locator("[role=dialog]").first.inner_text().split())
            page.locator("[role=dialog]").first.get_by_role("button", name=answer, exact=True).click()
            page.wait_for_timeout(1200)
        if page.locator("[role=dialog] input#location").count():
            seen["editor title"] = page.locator("[role=dialog]").first.inner_text().strip().splitlines()[0].strip()
            seen["editor"] = page.evaluate(INPUTS)
            if "lineMajor" in seen["editor"] and rotary:
                page.locator("select#lineMajor").select_option(rotary[0])
                page.locator("select#lineMinor").select_option(str(rotary[1]))
            if existing is None:
                page.locator("[role=dialog] input#location").fill(LOCATION)
            save = next(b for b in ("Add", "Replace", "Save") if b in page.evaluate(BUTTONS))
            page.locator("[role=dialog]").first.get_by_role("button", name=save, exact=True).click()

        # what the page asks after saving: every dialog is noted and left without changing anything
        for _ in range(4):
            page.wait_for_timeout(1500)
            if not page.locator("[role=dialog]").count():
                break
            dialog = page.locator("[role=dialog]").first
            buttons = page.evaluate(BUTTONS)
            seen["follow-ups"].append(" ".join(dialog.inner_text().split()))
            leave = next((b for b in ("Skip", "Cancel", "Dismiss") if b in buttons), buttons[-1])
            dialog.get_by_role("button", name=leave, exact=True).click()
        return seen
    finally:
        browser.close()


@pytest.fixture(scope="module", params=sorted(FILES), ids=lambda name: name[3:-4])
def readout(request, playwright_instance, front, admin_credentials):
    seen = read_out(playwright_instance, front, request.param, admin_credentials)
    seen["file"] = FILES[request.param]
    return seen


@pytest.fixture
def sent(readout):
    assert readout["statuses"][-1] == DECODED, readout["statuses"]
    assert len(readout["sent"]) == 1, "the page saved one smoke detector"
    return readout["sent"][0]


def date(text):
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))


def days_before(readout, days):
    return readout["read at"] - datetime.timedelta(days=days)


def close(a, b, hours=36):
    """Dates are told as days: the editor keeps the day, not the hour."""
    return abs((a - b).total_seconds()) <= hours * 3600


# -- listening ---------------------------------------------------------------------------------------------


def test_file_is_decoded(readout):
    assert "Waiting for audio signal…" in readout["statuses"]
    assert readout["statuses"][-1] == DECODED, readout["statuses"]
    assert "Serial: %d - Genius Plus X" % readout["file"]["sn"] in readout["summary"]


def test_editor_shows_what_was_read_and_locks_it(readout, sent):
    file, editor = readout["file"], readout["editor"]
    assert editor["smokeDetectorModel"]["value"] == str(GENIUS_PLUS_X)
    assert editor["smokeDetectorSN"]["value"] == str(file["sn"])
    assert editor["radioModuleModel"]["value"] == str(file["radio"])
    for field in ("smokeDetectorModel", "smokeDetectorSN", "smokeDetectorProductionDate", "radioModuleModel"):
        assert editor[field]["locked"], field + " was read out: not to be changed by hand"
    if file["radio"]:
        assert editor["radioModuleSN"]["value"] == str(file["radio_sn"])
        assert editor["radioModuleSN"]["locked"]
    assert not editor["location"]["locked"]
    # the rotary position is only asked for a radio module that does not tell it - and nothing is preset
    assert ("lineMajor" in editor) == (file["radio"] == FM_BASIS)
    if file["radio"] == FM_BASIS:
        assert editor["lineMajor"]["value"] == "", "not known"
        assert editor["lineMinor"]["locked"], "no digit without a letter"


# -- what the page sends to the gateway ------------------------------------------------------------------------


def test_smoke_detector_as_read(readout, sent):
    file, detector = readout["file"], sent["smokeDetector"]
    assert (detector["model"], detector["sn"]) == (GENIUS_PLUS_X, file["sn"])
    assert (detector["alarmCountTotal"], detector["alarmCountLast3Months"]) == file["alarms"]
    assert (detector["deinstallationCount"], detector["hoursInStorageMode"]) == (0, 0)
    assert detector["warrantyFlags"] == file["warranty"]
    assert detector["batteryLowFault"] is bool(file["status"] & 0x01)
    assert detector["deviceFault"] is bool(file["status"] & 0x02)
    assert detector["driftState"] == (file["status"] >> 3) & 0x0F
    assert detector["dirtForecastNegative"] is bool(file["status"] & 0x80)


def test_dates_are_counted_back_from_today(readout, sent):
    """The smoke detector tells ages in days; the page turns them into dates."""
    file, detector = readout["file"], sent["smokeDetector"]
    assert close(date(detector["productionDate"]), days_before(readout, file["age"]))
    assert close(date(detector["lastSelftest"]), days_before(readout, file["age"] - file["selftest"]))
    if file["last_alarm"] == NEVER:
        assert not detector.get("lastAlarm"), "never alarmed: no date"
    else:
        assert close(date(detector["lastAlarm"]), days_before(readout, file["age"] - file["last_alarm"]))


def test_radio_module_as_read(readout, sent):
    file, radio = readout["file"], sent["radioModule"]
    assert radio["model"] == file["radio"]
    assert radio["sn"] == file["radio_sn"]
    if not file["radio"]:
        return
    assert radio["radioInterference"] == pytest.approx(file["interference"], abs=0.01)
    assert radio["radioStateMask"] == file["state_mask"]
    assert radio["radioSwitchMask"] == 0x18
    assert radio["radioNetworkFault"] is bool(file["status"] & 0x04)


def test_alarm_line_as_read(readout, sent):
    file, radio = readout["file"], sent["radioModule"]
    if file["radio"] == FM_BASIS_X:
        assert (radio["lineId"], radio["lineCharacter"], radio["lineNumber"]) == file["line"]
        assert not radio.get("lineManual")
    elif file["radio"] == FM_BASIS:
        # nothing of the file's line byte: the ID stays unknown, the position is what was chosen in the editor
        assert not radio["lineId"]
        assert (radio["lineCharacter"], radio["lineNumber"], radio["lineManual"]) == (ROTARY[0], ROTARY[1], True)
    else:
        assert not radio.get("lineId") and not radio.get("lineCharacter")


def test_smoke_detector_is_marked_as_read_out(readout, sent):
    assert sent["registration"] == ACOUSTIC
    assert sent["readoutProtocolVersion"] == 5
    assert abs((date(sent["readoutTime"]) - readout["read at"]).total_seconds()) < 120
    assert sent["location"] == LOCATION
    assert sent["isAlarming"] is False


# -- what the page asks afterwards -------------------------------------------------------------------------


def test_faults_of_the_readout_are_pointed_out(readout, sent):
    warnings = [text for text in readout["follow-ups"] if text.startswith("Smoke Detector Fault Detected")]
    if not readout["file"]["faults"]:
        assert warnings == []
        return
    assert len(warnings) == 1
    listed = warnings[0][len("Smoke Detector Fault Detected"):].split("This smoke detector is malfunctioning")[0]
    assert listed.strip() == " ".join(readout["file"]["faults"])


def test_adoption_of_the_alarm_line_is_offered_only_if_the_readout_names_one(readout, sent, dev_gg):
    """A readout is no proof of whose the alarm line is: the page offers to adopt a line that is not registered."""
    file = readout["file"]
    offers = [text for text in readout["follow-ups"] if text.startswith("Alarm line not registered")]
    registered = [line["id"] for line in dev_gg.lines() if line["registered"]]
    if file["radio"] == FM_BASIS_X and file["line"][0] and file["line"][0] not in registered:
        assert len(offers) == 1 and "is on alarm line %d, which is not registered" % file["line"][0] in offers[0]
        assert offers[0].endswith("Skip Adopt alarm line")
    else:
        assert offers == []
    assert not [text for text in readout["follow-ups"] if text.startswith("Set alarm line")], \
        "the rotary position is not asked for after saving"


def test_nothing_was_written_to_the_gateway(readout, dev_gg):
    assert readout["cut off"] == []
    assert not [d for d in dev_gg.devices() if d["location"] == LOCATION]
    assert readout["errors"] == []


# -- an old radio module, added without choosing a rotary position ------------------------------------------------


@pytest.fixture(scope="module")
def old_module_left_open(playwright_instance, front, admin_credentials):
    return read_out(playwright_instance, front, OLD_MODULE, admin_credentials, rotary=None)


def test_old_module_added_without_a_rotary_position_stores_none(old_module_left_open):
    """Nothing was chosen: no position is sent - not the preset of a list, and not as entered by hand."""
    assert len(old_module_left_open["sent"]) == 1
    radio = old_module_left_open["sent"][0]["radioModule"]
    assert radio["model"] == FM_BASIS and radio["sn"] == FILES[OLD_MODULE]["radio_sn"]
    assert not radio.get("lineCharacter") and radio.get("lineNumber") is None
    assert not radio.get("lineManual")
    assert not radio.get("lineId")
    assert old_module_left_open["follow-ups"] == [], "and nothing is asked after saving"
    assert old_module_left_open["cut off"] == [] and old_module_left_open["errors"] == []


# -- a readout that meets a smoke detector the gateway already has ----------------------------------------------

KNOWN_ID, KNOWN_LOCATION = 900260, "Regression Known"
MET = "sd-battery-low.wav"


def known(sn, radio_sn):
    """A smoke detector as the gateway lists it, registered by hand some time ago."""
    return {"id": KNOWN_ID, "location": KNOWN_LOCATION, "isAlarming": False, "registration": 2,
            "smokeDetector": {"model": GENIUS_PLUS_X, "sn": sn, "productionDate": "2022-01-15T00:00:00.000Z"},
            "radioModule": {"model": FM_BASIS_X, "sn": radio_sn}}


@pytest.fixture(scope="module")
def same_detector(playwright_instance, front, admin_credentials):
    """The file is the smoke detector the gateway has under another location."""
    file = FILES[MET]
    return read_out(playwright_instance, front, MET, admin_credentials, existing=[known(file["sn"], file["radio_sn"])])


@pytest.fixture(scope="module")
def same_radio_module(playwright_instance, front, admin_credentials):
    """The radio module of the file sits on another smoke detector in the gateway's list."""
    return read_out(playwright_instance, front, MET, admin_credentials,
                    existing=[known(80900260, FILES[MET]["radio_sn"])])


def test_known_smoke_detector_is_updated_after_asking(same_detector):
    file = FILES[MET]
    assert same_detector["question"].startswith("Device already exists")
    assert 'SN %d already exists at "%s"' % (file["sn"], KNOWN_LOCATION) in same_detector["question"]
    assert "editor" not in same_detector, "an update needs no editor"
    assert len(same_detector["sent"]) == 1
    sent_ = same_detector["sent"][0]
    assert (sent_["id"], sent_["location"]) == (KNOWN_ID, KNOWN_LOCATION), "it stays the smoke detector it was"
    assert sent_["registration"] == ACOUSTIC and sent_["smokeDetector"]["batteryLowFault"] is True
    assert sent_["radioModule"]["lineId"] == file["line"][0]
    assert same_detector["cut off"] == [] and same_detector["errors"] == []


def test_known_radio_module_on_another_smoke_detector_replaces_it_after_asking(same_radio_module):
    file = FILES[MET]
    assert same_radio_module["question"].startswith("Radio module already assigned")
    assert 'SN %d is currently assigned to device at "%s"' % (file["radio_sn"], KNOWN_LOCATION) \
        in same_radio_module["question"]
    assert same_radio_module["editor title"] == "Replace smoke detector"
    assert same_radio_module["editor"]["location"]["value"] == KNOWN_LOCATION
    assert len(same_radio_module["sent"]) == 1
    sent_ = same_radio_module["sent"][0]
    assert (sent_["id"], sent_["location"]) == (KNOWN_ID, KNOWN_LOCATION), "place and position in the list are kept"
    assert sent_["smokeDetector"]["sn"] == file["sn"], "with the smoke detector that was read"
    assert same_radio_module["cut off"] == [] and same_radio_module["errors"] == []
