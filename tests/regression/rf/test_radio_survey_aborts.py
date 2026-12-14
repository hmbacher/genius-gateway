"""A discovery ended in each of its steps, and the ways it ends by itself.

Ended - by the user, by an alarm, by the radio switched off, by a restart - in the Signal Probe, while it waits for
the choice of the alarm lines, in the pause between two line tests, during a line test and while it waits for the
end of an alarm - where the radio cannot be switched off. Ended by itself: no choice in time, an empty choice ("Skip
line tests"), an alarm that lasts until the smoke detectors end the test. And an alarm line that is deleted while the
discovery runs.

Each case checks what the user sees afterwards and what is left behind: the end and its reason, whether the end of
the line test went on air, a line test left open and that it can be ended. Each case starts a discovery of its
own: a case that leaves the gateway busy fails the start of the next one. The cases that rf/test_radio_survey_radio.py
has - the user ends a line test, an alarm in a line test, a restart in a line test - are not repeated here.

Dev-GG transmits here: Signal Probes (D2), and the start and the end of line tests of two made-up alarm lines. The
alarms are of a made-up smoke detector, sent by the simulator. Dev-GG's radio is switched off for a minute at most and
on again after each case. The made-up modules are taken out of the survey afterwards, the result of the last
discovery is put away; the survey of Dev-GG is not cleared.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.cleanup import forget_made_up_modules, made_up_in_survey
from bench.events import EventStream
from conftest import wait_for

SURVEY = "/rest/radio-survey"
DISCOVERY = SURVEY + "/discovery"
LINES, CANCEL, END_TEST, DISMISS = (DISCOVERY + "/lines", DISCOVERY + "/cancel", DISCOVERY + "/end-test",
                                    DISCOVERY + "/dismiss")
RADIO, RADIO_STATUS = "/rest/cc1101/radio", "/rest/cc1101/status"
ALARMING = 900248   # registered, of LINE: its alarm stops the discovery
LINE = testdata.TEST_LINE + 0x19  # line settings by hand: an automatic one is A.0 until a frame of a detector told it
CODE = testdata.line_code("D", 3)
OTHER_LINE = testdata.TEST_LINE + 0x1A  # registered, without smoke detectors: its line setting is set by hand
OTHER_CODE = testdata.line_code("E", 5)
RUNNING = ("probe", "choose", "lines", "alarm-wait")
SENDING_S = 3.1  # the transmission window of a line test action
PROBE_S = 2 * 30  # two listening windows
LISTEN_S = 90  # a line test of a discovery
CHOOSE_S = 600  # the choice is waited for ten minutes
LINE_TEST_S = 900  # the smoke detectors end a line test by themselves after 15 minutes
OFF_S = 60  # the radio is switched off for at most this long

# How each of the three ends the discovery: its last step and the reason it names
ENDING = {"cancel": ("cancelled", "Ended by the user."),
          "alarm": ("alarm", "A smoke detector is alarming."),
          "radio-off": ("failed", "The radio was switched off.")}


def survey(dev_gg):
    return dev_gg.get(SURVEY)


def step(events, condition, since=0.0, timeout=15):
    """The first discovery event after `since` whose discovery meets `condition`."""
    return events.wait("radio-survey", lambda d: d.get("phase") == "discovery" and condition(d["discovery"]),
                       since=since, timeout=timeout)


def final(events, since, timeout=15):
    """The event that ends the discovery."""
    return step(events, lambda d: d["step"] not in RUNNING, since=since, timeout=timeout)


def start(dev_gg, lines=None):
    """Start a discovery: with the Signal Probe, or the line tests of `lines` only. Returns the time."""
    t = time.time()
    r = dev_gg.request("POST", DISCOVERY, json={} if lines is None else {"lines": lines})
    assert r.status_code == 202, "the discovery starts: %d %s" % (r.status_code, r.text)
    return t


def alarm(dev_gg, simulator, on):
    """The alarm of ALARMING on or off - sent again if the frame was lost on air. Returns once the gateway has it."""
    change = {"set_mask": sim.ALARM} if on else {"cleared_mask": sim.ALARM}
    for attempt in range(3):
        simulator.send(sim.status_change(ALARMING, line=LINE, code=CODE, **change),
                       "Aborts: alarm %s" % ("on" if on else "off"))
        if wait_for(lambda: dev_gg.device(ALARMING)["isAlarming"] == on, timeout=10):
            return time.time()
    raise AssertionError("the gateway did not take the alarm %s" % ("on" if on else "off"))


def radio(dev_gg, on):
    answer = dev_gg.post(RADIO, {"on": True} if on else {"on": False, "seconds": OFF_S})
    assert (answer["mode"] != "off") if on else (answer["mode"] == "off"), answer  # on: listening or sending
    return time.time()


def radio_mode(dev_gg):
    """rx, off - or tx while a frame is on air: waited for until it is out."""
    mode = dev_gg.get(RADIO_STATUS)["mode"]
    end = time.time() + 15
    while mode == "tx" and time.time() < end:
        time.sleep(0.5)
        mode = dev_gg.get(RADIO_STATUS)["mode"]
    return mode


def end(dev_gg, simulator, how):
    """End the running discovery: the user, an alarm or the radio switched off. Returns the time."""
    if how == "cancel":
        assert dev_gg.post(CANCEL) == {"success": True}
        return time.time()
    if how == "alarm":
        return alarm(dev_gg, simulator, True)
    return radio(dev_gg, False)


def line_test_runs(events, since, index=0):
    """The event that tells that the line test `index` runs; waited for until its start frame is out."""
    running = step(events, lambda d: d["step"] == "lines" and d["current"] == index and len(d["lines"]) > index
                   and d["lines"][index]["step"] == "running", since=since, timeout=LISTEN_S + 30)
    assert running is not None, "line test %d runs" % index
    time.sleep(SENDING_S + 1.5)
    return running


def end_open_test(dev_gg, line_id):
    """End the line test the discovery left open, as the page does."""
    assert dev_gg.post(END_TEST, {"lineId": line_id}) == {"success": True}
    time.sleep(SENDING_S + 1)
    answer = survey(dev_gg)
    assert "openTest" not in answer, "nothing left open"
    assert next(x for x in answer["discovery"]["lines"] if x["line"] == line_id)["endSent"] is True


def other_line():
    return testdata.alarm_line("Regression Aborts Other", OTHER_LINE, source=testdata.LINE_BY_HAND, code=OTHER_CODE)


@pytest.fixture(scope="module")
def lines(dev_gg, made_up):
    """Two made-up alarm lines: LINE with a registered made-up smoke detector, OTHER_LINE without."""
    assert made_up_in_survey(dev_gg) == [], "made-up radio modules left in the survey by an earlier test"
    made_up(testdata.detector(ALARMING, "Regression Aborts", line_id=LINE))
    line = testdata.alarm_line("Regression Aborts", LINE, source=testdata.LINE_BY_HAND, code=CODE)
    dev_gg.set_lines(dev_gg.lines() + [line, other_line()])
    time.sleep(2)
    yield
    forget_made_up_modules(dev_gg)


@pytest.fixture
def case(dev_gg, simulator, lines):
    """One case: nothing runs before it. Afterwards the radio is on, the alarm is over, a test left open is ended
    and the result is put away - whatever the case did not get to."""
    assert survey(dev_gg)["discovery"]["step"] not in RUNNING, "a discovery runs before the case"
    assert radio_mode(dev_gg) == "rx", "the radio is on before the case"
    assert dev_gg.device(ALARMING)["isAlarming"] is False, "no alarm before the case"
    with EventStream(dev_gg, "radio-survey", "config-check-probe") as events:
        time.sleep(1)  # the subscription is in before the discovery starts
        yield events
    if survey(dev_gg)["discovery"]["step"] in RUNNING:
        dev_gg.post(CANCEL)
        wait_for(lambda: survey(dev_gg)["discovery"]["step"] not in RUNNING, timeout=60)
    if radio_mode(dev_gg) == "off":
        radio(dev_gg, True)
    if dev_gg.device(ALARMING)["isAlarming"]:
        alarm(dev_gg, simulator, False)
    open_test = survey(dev_gg).get("openTest")
    if open_test:
        dev_gg.post(END_TEST, {"lineId": open_test["line"]})
        time.sleep(SENDING_S + 1)
    dev_gg.post(DISMISS)


def probe_cancelled(events, since):
    return events.wait("config-check-probe", lambda d: d.get("phase") == "cancelled", since=since, timeout=10)


# -- The Signal Probe -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["cancel", "alarm", "radio-off"])
def test_signal_probe_ended(dev_gg, simulator, case, how):
    events = case
    t = start(dev_gg)
    assert step(events, lambda d: d["step"] == "probe", since=t) is not None
    time.sleep(5)  # the gateway's own sweep is over: it hears the alarm
    at = end(dev_gg, simulator, how)
    last = final(events, since=t, timeout=20)
    assert last is not None
    assert last.time - at < 4, "it ends at once"
    d = last.data["discovery"]
    assert (d["step"], d["reason"]) == ENDING[how]
    assert d["lines"] == [] and d["current"] == -1
    assert probe_cancelled(events, t) is not None, "the Signal Probe is stopped"
    assert "openTest" not in survey(dev_gg)


def test_restart_in_the_signal_probe_leaves_nothing_running(dev_gg, case):
    events = case
    t = start(dev_gg)
    assert step(events, lambda d: d["step"] == "probe", since=t) is not None
    time.sleep(5)
    dev_gg.restart()
    answer = survey(dev_gg)
    assert answer["discovery"]["step"] == "idle", "nothing was sent that needs an end"
    assert "openTest" not in answer
    dev_gg.wait_settled()


# -- The choice of the alarm lines ----------------------------------------------------------------------------------

def choice_waits(dev_gg, events):
    """Start a discovery and wait for the choice of the alarm lines. Returns the event."""
    t = start(dev_gg)
    choosing = step(events, lambda d: d["step"] == "choose", since=t, timeout=PROBE_S + 15)
    assert choosing is not None, "the choice follows the Signal Probe"
    return choosing


@pytest.mark.parametrize("how", ["cancel", "alarm", "radio-off"])
def test_choice_ended(dev_gg, simulator, case, how):
    events = case
    choosing = choice_waits(dev_gg, events)
    time.sleep(2)
    at = end(dev_gg, simulator, how)
    last = final(events, since=choosing.time, timeout=20)
    assert last is not None and last.time - at < 4, "it ends at once"
    d = last.data["discovery"]
    assert (d["step"], d["reason"]) == ENDING[how]
    assert d["lines"] == []
    late = dev_gg.request("POST", LINES, json={"lines": [LINE]})
    assert late.status_code == 409, "a choice that comes now is refused"
    assert "openTest" not in survey(dev_gg)


def test_restart_in_the_choice_leaves_nothing_running(dev_gg, case):
    events = case
    choice_waits(dev_gg, events)
    dev_gg.restart()
    answer = survey(dev_gg)
    assert answer["discovery"]["step"] == "idle"
    assert "openTest" not in answer
    assert dev_gg.request("POST", LINES, json={"lines": [LINE]}).status_code == 409, "no choice is waited for"
    dev_gg.wait_settled()


def test_skip_line_tests_ends_with_the_signal_probe(dev_gg, case):
    """"Skip line tests" sends an empty choice."""
    events = case
    choosing = choice_waits(dev_gg, events)
    assert dev_gg.post(LINES, {"lines": []}) == {"success": True}
    last = final(events, since=choosing.time, timeout=10)
    assert last is not None
    d = last.data["discovery"]
    assert d["step"] == "done" and not d.get("reason") and d["lines"] == []
    assert d["withProbe"] is True


# -- The pause between two line tests -------------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["cancel", "radio-off"])
def test_pause_between_two_line_tests_ended(dev_gg, simulator, case, how):
    """Ended as soon as the first test is over: the second one is not started. (An alarm cannot be timed into
    the pause of two seconds from here; the gateway asks the same question before it starts a line test.)"""
    events = case
    t = start(dev_gg, [LINE, OTHER_LINE])
    first = step(events, lambda d: len(d["lines"]) == 2 and d["lines"][0]["step"] == "done", since=t,
                 timeout=LISTEN_S + 30)
    assert first is not None, "the first line test ran its full time"
    at = end(dev_gg, simulator, how)
    assert at - first.time < 1.5, "in the pause"
    last = final(events, since=t, timeout=10)
    assert last is not None and last.time - at < 4
    d = last.data["discovery"]
    assert (d["step"], d["reason"]) == ENDING[how]
    done, skipped = d["lines"]
    assert done["step"] == "done" and done["endSent"] is True
    assert skipped["step"] == "skipped" and skipped["started"] is False and skipped["endSent"] is False
    assert "openTest" not in survey(dev_gg)


# -- A line test ----------------------------------------------------------------------------------------------------

def test_radio_switched_off_in_a_line_test_leaves_it_open(dev_gg, case):
    """No end can be sent: the test is left open, and it is ended once the radio is on again."""
    events = case
    t = start(dev_gg, [LINE, OTHER_LINE])
    line_test_runs(events, t)
    at = radio(dev_gg, False)
    last = final(events, since=t, timeout=10)
    assert last is not None and last.time - at < 4
    d = last.data["discovery"]
    assert (d["step"], d["reason"]) == ENDING["radio-off"]
    ended, skipped = d["lines"]
    assert ended["step"] == "failed" and ended["reason"] == "The radio was switched off."
    assert ended["started"] is True and ended["endSent"] is False
    assert skipped["step"] == "skipped" and skipped["started"] is False
    answer = survey(dev_gg)
    assert answer["openTest"]["line"] == LINE and answer["openTest"]["code"] == CODE

    refused = dev_gg.request("POST", END_TEST, json={"lineId": LINE})
    assert refused.status_code == 409 and refused.json()["reason"] == "Radio is switched off."
    radio(dev_gg, True)
    end_open_test(dev_gg, LINE)


def test_line_deleted_during_the_discovery_is_tested_with_its_line_setting(dev_gg, case):
    """The gateway does not have the line any more when its turn comes: it is tested with the line setting it had
    at the start - and it is not registered again."""
    events = case
    t = start(dev_gg, [LINE, OTHER_LINE])
    line_test_runs(events, t)
    dev_gg.set_lines([line for line in dev_gg.lines() if line["id"] != OTHER_LINE])
    try:
        second = line_test_runs(events, t, index=1)
        assert second.data["discovery"]["lines"][1]["started"] is True
        assert dev_gg.post(CANCEL) == {"success": True}
        last = final(events, since=t, timeout=20)
        assert last is not None
        d = last.data["discovery"]
        assert d["step"] == "cancelled"
        tested = d["lines"][1]
        assert (tested["line"], tested["code"], tested["step"]) == (OTHER_LINE, OTHER_CODE, "stopped")
        assert tested["endSent"] is True, "ended with its line setting as well"
        assert not any(line["id"] == OTHER_LINE for line in dev_gg.lines()), "not registered again"
        assert "openTest" not in survey(dev_gg)
    finally:
        if not any(line["id"] == OTHER_LINE for line in dev_gg.lines()):
            dev_gg.set_lines(dev_gg.lines() + [other_line()])


# -- Waiting for the end of an alarm --------------------------------------------------------------------------------

def alarm_waits(dev_gg, simulator, events):
    """A line test of LINE, stopped by an alarm that goes on. Returns (start time, the alarm-wait event)."""
    t = start(dev_gg, [LINE])
    line_test_runs(events, t)
    alarm(dev_gg, simulator, True)
    waiting = step(events, lambda d: d["step"] == "alarm-wait", since=t, timeout=10)
    assert waiting is not None
    assert waiting.data["discovery"]["lines"][0]["endSent"] is False
    time.sleep(3)
    return t, waiting


def test_cancel_while_waiting_for_the_end_of_an_alarm_leaves_the_test_open(dev_gg, simulator, case):
    """Nothing is sent during an alarm: the test stays open, and it is ended after the alarm."""
    events = case
    t, _ = alarm_waits(dev_gg, simulator, events)
    at = end(dev_gg, simulator, "cancel")
    last = final(events, since=t, timeout=10)
    assert last is not None and last.time - at < 4, "it stops waiting at once"
    d = last.data["discovery"]
    assert (d["step"], d["reason"]) == ENDING["alarm"], "the alarm ended the discovery, the user the wait"
    assert d["lines"][0]["step"] == "alarm" and d["lines"][0]["endSent"] is False
    assert survey(dev_gg)["openTest"]["line"] == LINE

    refused = dev_gg.request("POST", END_TEST, json={"lineId": LINE})
    assert refused.status_code == 409 and refused.json()["reason"] == "A smoke detector is alarming."
    alarm(dev_gg, simulator, False)
    end_open_test(dev_gg, LINE)


def test_radio_is_not_switched_off_while_waiting_for_the_end_of_an_alarm(dev_gg, simulator, case):
    """During an alarm the radio stays on: the gateway would not hear the end of the alarm. The discovery goes on
    waiting, and the end of the test follows the alarm."""
    events = case
    t, _ = alarm_waits(dev_gg, simulator, events)
    refused = dev_gg.request("POST", RADIO, json={"on": False, "seconds": OFF_S})
    assert refused.status_code == 409 and refused.json()["reason"] == "A smoke detector is alarming."
    assert radio_mode(dev_gg) == "rx"
    time.sleep(2)
    assert survey(dev_gg)["discovery"]["step"] == "alarm-wait", "it goes on waiting"
    over_at = alarm(dev_gg, simulator, False)
    last = final(events, since=t, timeout=30)
    assert last is not None and SENDING_S - 0.5 < last.time - over_at < 15, "the end is on air once the alarm is over"
    d = last.data["discovery"]
    assert (d["step"], d["reason"]) == ENDING["alarm"]
    assert d["lines"][0]["endSent"] is True
    assert "openTest" not in survey(dev_gg)


def test_restart_while_waiting_for_the_end_of_an_alarm_leaves_the_test_open(dev_gg, simulator, case):
    events = case
    alarm_waits(dev_gg, simulator, events)
    dev_gg.restart()
    answer = survey(dev_gg)
    d = answer["discovery"]
    assert d["step"] == "interrupted"
    assert answer["openTest"]["line"] == LINE and answer["openTest"]["code"] == CODE
    assert d["lines"][0]["started"] is True and d["lines"][0]["endSent"] is False

    # The alarm lasts over the restart - for the gateway as a whole, too (up to 1.7.0 only for the detector)
    assert dev_gg.device(ALARMING)["isAlarming"] is True, "the detector reports its alarm once: it is kept"
    for path, body in ((END_TEST, {"lineId": LINE}), (DISCOVERY, {"lines": [LINE]}),
                       (RADIO, {"on": False, "seconds": OFF_S})):
        refused = dev_gg.request("POST", path, json=body)
        assert (refused.status_code, refused.json().get("reason")) == (409, "A smoke detector is alarming."), path
    boot, after = [], 0
    for _ in range(100):  # the log is read in pieces
        piece = dev_gg.get("/rest/log", params={"after": after})
        boot += [line[3] for line in piece["lines"]]
        after = piece["next"]
        if not piece["more"]:
            break
    assert [text for text in boot if "were alarming before the restart" in text], "the start says so in the log"
    alarm(dev_gg, simulator, False)
    end_open_test(dev_gg, LINE)
    dev_gg.wait_settled()


# -- Ended by itself, after a long wait -----------------------------------------------------------------------------

@pytest.mark.slow
def test_no_choice_in_time_ends_with_the_signal_probe(dev_gg, case):
    events = case
    choosing = choice_waits(dev_gg, events)
    assert choosing.data["discovery"]["stepMs"] == CHOOSE_S * 1000
    last = final(events, since=choosing.time, timeout=CHOOSE_S + 30)
    assert last is not None
    assert CHOOSE_S - 2 < last.time - choosing.time < CHOOSE_S + 10, "after ten minutes"
    d = last.data["discovery"]
    assert (d["step"], d["reason"]) == ("done", "No alarm lines were chosen in time.")
    assert d["lines"] == []
    late = dev_gg.request("POST", LINES, json={"lines": [LINE]})
    assert late.status_code == 409, "a choice that comes now is refused"


@pytest.mark.slow
def test_alarm_until_the_test_is_over_leaves_nothing_open(dev_gg, simulator, case):
    """The smoke detectors end the test by themselves after 15 minutes: the gateway stops waiting then, sends
    nothing and offers nothing to end."""
    events = case
    t, waiting = alarm_waits(dev_gg, simulator, events)
    left_s = waiting.data["discovery"]["stepMs"] / 1000
    assert LINE_TEST_S - LISTEN_S < left_s < LINE_TEST_S, "it waits until the test is over"
    progress = step(events, lambda d: d["step"] == "alarm-wait", since=waiting.time + 3, timeout=15)
    assert progress is not None, "the bar is kept up to date while it waits"
    last = final(events, since=t, timeout=left_s + 30)
    assert last is not None
    assert abs(last.time - (waiting.time + left_s)) < 10, "at the end of the test"
    d = last.data["discovery"]
    assert (d["step"], d["reason"]) == ENDING["alarm"]
    over = d["lines"][0]
    assert over["step"] == "alarm" and over["endSent"] is False
    assert over["testLeftMs"] == 0, "the page offers no end: the test is over"
    answer = survey(dev_gg)
    assert "openTest" not in answer, "the smoke detectors ended it themselves"
    assert answer["discovery"]["lines"][0]["testLeftMs"] == 0
    alarm(dev_gg, simulator, False)
