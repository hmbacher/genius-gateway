"""The radio survey with frames over the air: a discovery - Signal Probe, choice of the alarm lines, line tests -
on made-up alarm lines, and what the gateway takes from the answers radio modules give each other ("who hears
me?") and from other frames.

Dev-GG transmits here: a Signal Probe (Hans 2026-11-29: it may be sent, D2), and the start and the end of line
tests on two made-up alarm lines of the gateway - one with smoke detectors, one whose line setting only its radio
module tells. A third made-up line is only heard: it cannot be chosen. The answers come from
the simulator, each of a made-up radio module - never a question, which real modules in range would answer.
Real modules answer the Signal Probe as well and may talk during a test: they are left out before anything is
compared, counts are compared as "at least", and only made-up alarm lines are ever chosen for a line test.
An alarm of a made-up smoke detector stops the discovery.

What the survey takes from other frames comes afterwards: a status change that a module passes on, and the
reports of the radio link supervision - one module misses another, one still hears it.

The made-up modules are taken out of the survey afterwards, and the result of the discovery is put away. The
survey of Dev-GG is not cleared.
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
CLEAR, FORGET = SURVEY + "/clear", SURVEY + "/forget"
PROBE = "/rest/config-check-probe"
ONE, TWO, UNKNOWN, LATER, STRANGER, QUIET, ALONE = 900271, 900272, 900273, 900274, 900275, 900276, 900279
LINE = testdata.TEST_LINE + 0x1B
CODE = testdata.line_code("B", 2)
SECOND_LINE = testdata.TEST_LINE + 0x1D  # registered, no smoke detector: its line setting is not known
SECOND_CODE = testdata.line_code("C", 4)
NEW_LINE = testdata.TEST_LINE + 0x17  # not registered: only the Signal Probe finds it
NEW_CODE = testdata.line_code("D", 1)
SENDING_S = 3.1  # the transmission window of a line test action
PROBE_S = 2 * 30  # two listening windows; the sweeps of the gateway are on air while it listens
LISTEN_S = 90  # a line test of a discovery
ONE_LEVEL, STRANGER_LEVEL, OTHER_LEVEL, ALONE_LEVEL = -57, -63, -50, -68  # how well a module heard the Signal Probe


def survey_of(dev_gg):
    """(modules by serial number, the whole answer) - made-up modules only."""
    answer = dev_gg.get(SURVEY)
    return {m["sn"]: m for m in answer["modules"] if sim.is_made_up_module(m["sn"])}, answer


def made_up_only(responders):
    """{serial: answer} of the made-up modules - the real ones are dropped unseen."""
    return {r["sn"]: r for r in responders if sim.is_made_up_module(r["sn"])}


def hears(module):
    return sorted(link[0] for link in module["hears"] if sim.is_made_up_module(link[0]))


def misses(module):
    return sorted(link[0] for link in module.get("misses", []) if sim.is_made_up_module(link[0]))


def known_from(module, serial):
    """What the link to `serial` is known from (1 answer to a question, 2 passed-on packet, 4 supervision), 0: no link."""
    return next((link[2] for link in module["hears"] if link[0] == serial), 0)


def module_now(dev_gg, device_id):
    return survey_of(dev_gg)[0][sim.module_of(device_id)]


def step(events, condition, since=0.0, timeout=15):
    """The first discovery event after `since` whose discovery meets `condition`."""
    return events.wait("radio-survey", lambda d: d.get("phase") == "discovery" and condition(d["discovery"]),
                       since=since, timeout=timeout)


def answers_during_a_test(simulator):
    """ONE and TWO hear each other; TWO hears QUIET, which the gateway does not hear itself; UNKNOWN hears ONE,
    its answer reaching the gateway by way of TWO. ONE, TWO and QUIET asked: they are of the line under test.
    UNKNOWN only answered: a module of another installation."""
    simulator.send(sim.who_hears_me_response(ONE, TWO, CODE), "Survey: ONE hears TWO", settle=1)
    simulator.send(sim.who_hears_me_response(TWO, ONE, CODE), "Survey: TWO hears ONE", settle=1)
    simulator.send(sim.who_hears_me_response(TWO, QUIET, CODE), "Survey: TWO hears QUIET", settle=1)
    simulator.send(sim.who_hears_me_response(UNKNOWN, ONE, CODE, sender=sim.module_of(TWO)),
                   "Survey: UNKNOWN hears ONE (passed on)", settle=1)


@pytest.fixture(scope="module")
def line(dev_gg, made_up, register_lines):
    """Two registered made-up smoke detectors and their made-up alarm line, and a second line of the gateway
    that has no smoke detector."""
    assert made_up_in_survey(dev_gg) == [], "made-up radio modules left in the survey by an earlier test"
    assert not any(line["id"] == NEW_LINE for line in dev_gg.lines())
    made_up(testdata.detector(ONE, "Regression Survey One", line_id=LINE))
    made_up(testdata.detector(TWO, "Regression Survey Two", line_id=LINE))
    register_lines(dev_gg.lines() + [testdata.alarm_line("Regression Survey", LINE, code=CODE),
                                     testdata.alarm_line("Regression Survey Second", SECOND_LINE)])
    time.sleep(2)
    yield LINE
    if dev_gg.get(SURVEY)["discovery"]["step"] in ("probe", "choose", "lines", "alarm-wait"):
        dev_gg.post(CANCEL)
        wait_for(lambda: dev_gg.get(SURVEY)["discovery"]["step"] not in ("probe", "choose", "lines", "alarm-wait"),
                 timeout=30)
    dev_gg.post(DISMISS)
    forget_made_up_modules(dev_gg)


@pytest.fixture(scope="module")
def discovered(dev_gg, simulator, line):
    """A discovery with a Signal Probe. Chosen: the line with the smoke detectors, then the one without. The
    first test runs its full time; an alarm stops the second. A line that is only heard is refused before."""
    # Known before: LATER, a module of the line, from an earlier answer only. A frame can be lost on air
    # (seen 2026-12-13 with the first frame of a run): sent again if the line did not arrive.
    # Its answer tells a level, but the Signal Probe was not Dev-GG's: the level is not taken.
    for attempt in range(2):
        simulator.send(sim.probe_response(LATER, line=LINE, code=CODE, level=OTHER_LEVEL),
                       "Survey: LATER names its line", settle=1)
        if wait_for(lambda: survey_of(dev_gg)[0].get(sim.module_of(LATER), {}).get("line") == LINE, timeout=8):
            break
    assert survey_of(dev_gg)[0][sim.module_of(LATER)]["line"] == LINE, "LATER's answer names its alarm line"
    simulator.send(sim.who_hears_me_response(LATER, TWO, CODE), "Survey: LATER hears TWO (before)", settle=1)
    wait_for(lambda: hears(survey_of(dev_gg)[0].get(sim.module_of(LATER), {"hears": []})) == [sim.module_of(TWO)],
             timeout=15)
    before, _ = survey_of(dev_gg)

    with EventStream(dev_gg, "radio-survey") as events:
        time.sleep(1)  # the subscription is in before the discovery starts
        t = time.time()
        r = dev_gg.request("POST", DISCOVERY, json={})
        assert r.status_code == 202, r.status_code
        probing = step(events, lambda d: d["step"] == "probe", since=t)
        again = dev_gg.request("POST", DISCOVERY, json={})
        probe = dev_gg.request("POST", PROBE)
        if probe.status_code == 202:
            dev_gg.post(PROBE + "/cancel")
        clear = dev_gg.request("POST", CLEAR).status_code
        too_early = dev_gg.request("POST", LINES, json={"lines": [LINE]})
        time.sleep(4)  # the gateway's own sweep is over
        simulator.send(sim.probe_response(ONE, line=LINE, code=CODE, level=ONE_LEVEL),
                       "Discovery: ONE answers the Signal Probe", settle=1)
        simulator.send(sim.probe_response(STRANGER, line=NEW_LINE, code=NEW_CODE, level=STRANGER_LEVEL),
                       "Discovery: a module of a line Dev-GG does not have answers", settle=1)
        simulator.send(sim.probe_response(ALONE, line=SECOND_LINE, code=SECOND_CODE, level=ALONE_LEVEL),
                       "Discovery: a module of the line without smoke detectors answers", settle=1)
        listed = step(events, lambda d: d["step"] == "probe" and len(made_up_only(d["responders"])) == 3, since=t)
        choosing = step(events, lambda d: d["step"] == "choose", since=t, timeout=PROBE_S + 15)

        not_registered = dev_gg.request("POST", LINES, json={"lines": [LINE, NEW_LINE]})
        heard = [x for x in dev_gg.lines() if x["id"] == NEW_LINE]
        chose = dev_gg.post(LINES, {"lines": [LINE, SECOND_LINE]})
        running = step(events, lambda d: d["step"] == "lines" and d["lines"][0]["step"] == "running",
                       since=choosing.time, timeout=30)
        time.sleep(SENDING_S + 1.5)  # the start of the line test is out
        answers_during_a_test(simulator)
        wait_for(lambda: len(hears(survey_of(dev_gg)[0][sim.module_of(UNKNOWN)])) == 1, timeout=15)
        during, _ = survey_of(dev_gg)

        second = step(events, lambda d: d["current"] == 1 and d["lines"][1]["step"] == "running", since=running.time,
                      timeout=LISTEN_S + 30)
        after_first, answer_after_first = survey_of(dev_gg)

        time.sleep(SENDING_S + 1.5)
        alarm_at = simulator.send(sim.status_change(ONE, set_mask=sim.ALARM, line=LINE, code=CODE),
                                  "Discovery: an alarm during a line test")
        waiting = step(events, lambda d: d["step"] == "alarm-wait", since=second.time, timeout=20)
        time.sleep(3)
        over_at = simulator.send(sim.status_change(ONE, cleared_mask=sim.ALARM, line=LINE, code=CODE),
                                 "Discovery: the alarm is over")
        final = step(events, lambda d: d["step"] == "alarm", since=t, timeout=40)
        time.sleep(3)
        discovery = [e for e in events.since(t, "radio-survey") if e.data.get("phase") == "discovery"]
        changed = [e for e in events.since(t, "radio-survey") if e.data.get("phase") == "changed"]
    return {"before": before, "started": t, "accepted": r.json(), "probing": probing, "again": again,
            "probe": probe.status_code, "clear": clear, "too_early": too_early, "listed": listed,
            "choosing": choosing, "not_registered": not_registered, "heard": heard, "chose": chose, "running": running, "during": during, "second": second,
            "after_first": after_first, "answer_after_first": answer_after_first, "alarm_at": alarm_at,
            "waiting": waiting, "over_at": over_at, "final": final, "discovery": discovery, "changed": changed}


def test_discovery_is_accepted_and_starts_with_the_signal_probe(discovered):
    probing = discovered["probing"]
    assert probing is not None, "an event comes with the start"
    d = probing.data["discovery"]
    assert discovered["accepted"] == {"success": True, "id": d["id"]}
    assert d["withProbe"] is True and d["current"] == -1 and d["lines"] == []
    assert (PROBE_S - 1) * 1000 < d["stepMs"] < (PROBE_S + 1) * 1000
    assert d["elapsedMs"] < 3000


def test_nothing_else_starts_while_it_runs(discovered):
    assert discovered["again"].status_code == 409 and "already running" in discovered["again"].json()["reason"]
    assert discovered["probe"] == 409, "no Signal Probe of its own during a discovery"
    assert discovered["clear"] == 409, "the survey is not cleared under a running discovery"
    assert discovered["too_early"].status_code == 409, "no choice of lines while the Signal Probe runs"


def test_answers_to_the_signal_probe_are_listed_as_they_come(discovered):
    listed = discovered["listed"]
    assert listed is not None and listed.time - discovered["started"] < 20, "listed while the Signal Probe runs"
    answers = made_up_only(listed.data["discovery"]["responders"])
    one, stranger, alone = (answers[sim.module_of(d)] for d in (ONE, STRANGER, ALONE))
    assert (one["line"], one["code"], one["known"]) == (LINE, CODE, True)
    assert (stranger["line"], stranger["code"], stranger["known"]) == (NEW_LINE, NEW_CODE, False)
    assert (alone["line"], alone["code"], alone["known"]) == (SECOND_LINE, SECOND_CODE, False)
    for answer in (one, stranger, alone):
        assert -110 < answer["rssi"] < -10
    assert (one["gwRssi"], stranger["gwRssi"], alone["gwRssi"]) == (ONE_LEVEL, STRANGER_LEVEL, ALONE_LEVEL), \
        "how well they heard the probe"


def test_survey_keeps_how_well_a_module_heard_the_probe_of_the_gateway(discovered):
    """Only from an answer to Dev-GG's own Signal Probe: LATER answered another one before the discovery."""
    assert "gwRssi" not in discovered["before"][sim.module_of(LATER)]
    for device, level in ((ONE, ONE_LEVEL), (STRANGER, STRANGER_LEVEL)):
        module = discovered["after_first"][sim.module_of(device)]
        assert module["gwRssi"] == level, device
        assert abs(module["gwRssiTime"] - time.time()) < 900, device
    assert "gwRssi" not in discovered["after_first"][sim.module_of(TWO)], "it did not answer the probe"


def test_choice_of_the_lines_comes_after_the_signal_probe(discovered):
    choosing = discovered["choosing"]
    assert choosing is not None
    took = choosing.time - discovered["started"]
    assert PROBE_S - 1 < took < PROBE_S + 10, took
    d = choosing.data["discovery"]
    assert d["stepMs"] == 600000, "the choice is waited for ten minutes"
    assert set(made_up_only(d["responders"])) == {sim.module_of(x) for x in (ONE, STRANGER, ALONE)}
    assert discovered["chose"] == {"success": True}


def test_line_that_is_only_heard_cannot_be_chosen(discovered):
    """The gateway sends for its own alarm lines only. The answer to the Signal Probe listed the line."""
    refused = discovered["not_registered"]
    assert refused.status_code == 409 and refused.json()["reason"] == "Alarm line is not registered."
    assert [(x["name"], x["registered"]) for x in discovered["heard"]] == [("Line %d" % NEW_LINE, False)]
    lines = discovered["running"].data["discovery"]["lines"]
    assert NEW_LINE not in [x["line"] for x in lines], "the choice that followed stands on its own"


def test_lines_are_tested_in_the_chosen_order(discovered):
    lines = discovered["running"].data["discovery"]["lines"]
    assert [(x["line"], x["code"], x["registered"]) for x in lines] == [(LINE, CODE, True),
                                                                        (SECOND_LINE, SECOND_CODE, True)]
    assert lines[0]["started"] is True and lines[1]["step"] == "waiting"
    assert discovered["running"].data["discovery"]["stepMs"] == LISTEN_S * 1000


def test_progress_comes_every_second_and_counts_up(discovered):
    progress = [e.data["discovery"] for e in discovered["discovery"]
                if e.time < discovered["second"].time and e.data["discovery"]["step"] == "lines"
                and e.data["discovery"]["current"] == 0 and e.data["discovery"]["lines"][0]["step"] == "running"]
    assert len(progress) >= 60
    elapsed = [p["elapsedMs"] for p in progress]
    assert elapsed == sorted(elapsed)
    steps = [b - a for a, b in zip(elapsed, elapsed[1:])]
    assert all(600 < s < 2500 for s in steps), steps
    counts = [p["lines"][0]["modules"] for p in progress]
    assert counts == sorted(counts) and counts[-1] >= 3
    assert progress[-1]["lines"][0]["others"] >= 1
    assert progress[-1]["lines"][0]["links"] >= 4


def test_answers_tell_who_hears_whom(discovered):
    one, two, unknown, quiet = (discovered["during"][sim.module_of(d)] for d in (ONE, TWO, UNKNOWN, QUIET))
    assert hears(one) == [sim.module_of(TWO)]
    assert {sim.module_of(ONE), sim.module_of(QUIET)} <= set(hears(two))
    assert hears(unknown) == [sim.module_of(ONE)]
    assert hears(quiet) == []


def test_modules_that_asked_in_the_line_test_are_of_the_line(discovered):
    """A module asks only in a test of its own line. One that only answered belongs to another installation."""
    during = discovered["during"]
    for device in (ONE, TWO, QUIET):
        assert during[sim.module_of(device)].get("line") == LINE, device
    assert "line" not in during[sim.module_of(UNKNOWN)], "it only answered"
    assert "rssi" not in during[sim.module_of(QUIET)], "known from the answer of another module only"


def test_gateway_keeps_how_well_it_heard_the_modules_it_heard_itself(discovered):
    one, two, unknown = (discovered["during"][sim.module_of(d)] for d in (ONE, TWO, UNKNOWN))
    for module in (one, two):
        assert -110 < module["rssi"] < -10
        assert abs(module["rssiTime"] - time.time()) < 600
        assert module["code"] == CODE, "the line setting the module names in its frames"
    assert "rssi" not in unknown and "rssiTime" not in unknown, "an answer that was passed on says nothing about it"
    assert "code" not in unknown


def test_line_test_that_ran_its_full_time_is_done(discovered):
    first = discovered["second"].data["discovery"]["lines"][0]
    assert first["step"] == "done" and first["started"] is True and first["endSent"] is True
    assert first["modules"] >= 3 and first["others"] >= 1 and first["links"] >= 4
    assert {sim.module_of(d) for d in (ONE, TWO, QUIET, UNKNOWN)} <= set(first["heard"]), "the others included"
    took = discovered["second"].time - discovered["running"].time
    assert LISTEN_S < took < LISTEN_S + 25, "full time, the end on air, a pause, the next start"
    runs = [run for run in discovered["answer_after_first"]["runs"] if run["line"] == LINE]
    assert len(runs) == 1 and (runs[0]["modules"], runs[0]["links"]) == (first["modules"], first["links"])
    assert abs(runs[0]["time"] - time.time()) < 900


def test_it_replaces_what_earlier_tests_said_about_the_line(discovered):
    """LATER, of the line and no smoke detector of Dev-GG, was not heard: its old link goes, and with it LATER."""
    assert hears(discovered["before"][sim.module_of(LATER)]) == [sim.module_of(TWO)]
    after = discovered["after_first"]
    assert sim.module_of(LATER) not in after
    assert set(after) >= {sim.module_of(d) for d in (ONE, TWO, QUIET, UNKNOWN, STRANGER, ALONE)}
    assert hears(after[sim.module_of(ONE)]) == [sim.module_of(TWO)], "what it heard now stays"


def test_line_without_smoke_detectors_is_tested_with_the_setting_its_module_told(dev_gg, discovered):
    second = discovered["second"].data["discovery"]["lines"][1]
    assert (second["line"], second["code"], second["registered"], second["started"]) == \
        (SECOND_LINE, SECOND_CODE, True, True)
    assert next(x for x in dev_gg.lines() if x["id"] == NEW_LINE)["registered"] is False, \
        "the discovery registers nothing"


def test_alarm_stops_the_discovery_and_the_end_follows_the_alarm(discovered):
    waiting, final = discovered["waiting"], discovered["final"]
    assert waiting is not None and waiting.time - discovered["alarm_at"] < 8, "stopped at once"
    assert waiting.data["discovery"]["lines"][1]["step"] == "alarm"
    assert waiting.data["discovery"]["lines"][1]["endSent"] is False, "nothing is sent during the alarm"
    assert final is not None and final.time > discovered["over_at"]
    assert SENDING_S - 0.5 < final.time - discovered["over_at"] < 15, "the end is on air once the alarm is over"
    d = final.data["discovery"]
    assert d["reason"] == "A smoke detector is alarming."
    assert d["lines"][1]["step"] == "alarm" and d["lines"][1]["endSent"] is True
    assert "testLeftMs" not in d["lines"][1]
    assert "elapsedMs" not in d, "no time once it is over"


def test_web_clients_are_told_to_read_the_survey_again(discovered):
    changed = discovered["changed"]
    assert any(e.time < discovered["second"].time for e in changed), "after the first line test"
    assert any(e.time >= discovered["final"].time - 1 for e in changed), "at the end"
    assert all(set(e.data) == {"phase"} for e in changed)


def test_result_stays_until_it_is_put_away(dev_gg, discovered):
    d = dev_gg.get(SURVEY)["discovery"]
    assert d["step"] == "alarm" and d["id"] == discovered["final"].data["discovery"]["id"]
    assert not [run for run in dev_gg.get(SURVEY)["runs"] if run["line"] == SECOND_LINE], \
        "a stopped test replaces nothing"
    assert dev_gg.post(DISMISS) == {"success": True}
    assert dev_gg.get(SURVEY)["discovery"] == {"id": d["id"], "step": "idle"}


def test_cancel_ends_the_line_test_on_air_at_once(dev_gg, discovered):
    """Line tests without a Signal Probe, as to test a line again; the user ends it."""
    runs_before = [run for run in dev_gg.get(SURVEY)["runs"] if run["line"] == LINE]
    with EventStream(dev_gg, "radio-survey") as events:
        time.sleep(1)
        t = time.time()
        r = dev_gg.request("POST", DISCOVERY, json={"lines": [LINE, SECOND_LINE]})
        assert r.status_code == 202, r.text
        running = step(events, lambda d: d["step"] == "lines" and d["lines"][0]["step"] == "running", since=t)
        assert running is not None and running.data["discovery"]["withProbe"] is False
        time.sleep(SENDING_S + 3)
        cancel_at = time.time()
        assert dev_gg.post(CANCEL) == {"success": True}
        final = step(events, lambda d: d["step"] == "cancelled", since=t, timeout=30)
    assert final is not None
    assert SENDING_S - 0.5 < final.time - cancel_at < 12, "the end is on air before the discovery is over"
    first, second = final.data["discovery"]["lines"]
    assert first["step"] == "stopped" and first["endSent"] is True and "reason" not in first
    assert second["step"] == "skipped" and second["started"] is False
    assert [run for run in dev_gg.get(SURVEY)["runs"] if run["line"] == LINE] == runs_before, "it replaces nothing"
    assert dev_gg.post(DISMISS) == {"success": True}


def test_line_test_open_at_a_restart_can_be_ended_afterwards(dev_gg, discovered):
    r = dev_gg.request("POST", DISCOVERY, json={"lines": [LINE]})
    assert r.status_code == 202, r.text
    assert wait_for(lambda: dev_gg.get(SURVEY)["discovery"]["lines"][0]["started"], timeout=15)
    time.sleep(SENDING_S + 1)
    dev_gg.restart()
    answer = dev_gg.get(SURVEY)
    d = answer["discovery"]
    assert d["step"] == "interrupted"
    assert answer["openTest"]["line"] == LINE and answer["openTest"]["code"] == CODE
    assert abs(answer["openTest"]["time"] - time.time()) < 300
    open_test = d["lines"][0]
    assert open_test["line"] == LINE and open_test["started"] is True and open_test["endSent"] is False
    # -1 only if the gateway had no valid time at the start of the test or after the restart
    assert 0 < open_test["testLeftMs"] <= 900000 or open_test["testLeftMs"] == -1, open_test["testLeftMs"]

    assert dev_gg.post(END_TEST, {"lineId": LINE}) == {"success": True}
    time.sleep(SENDING_S + 1)
    answer = dev_gg.get(SURVEY)
    assert "openTest" not in answer and answer["discovery"]["lines"][0]["endSent"] is True
    assert dev_gg.request("POST", END_TEST, json={"lineId": LINE}).status_code == 404, "nothing left to end"

    # the result is shown after a restart as well, until it is put away
    dev_gg.restart()
    kept = dev_gg.get(SURVEY)
    assert "result" not in kept, "the file keeps it, the answer has it as the discovery"
    assert kept["discovery"]["id"] == d["id"] and kept["discovery"]["step"] == "interrupted"
    assert kept["discovery"]["reason"] == d["reason"]
    line = kept["discovery"]["lines"][0]
    assert line["line"] == LINE and line["started"] is True and line["endSent"] is True
    assert line["step"] == open_test["step"] and line["reason"] == open_test["reason"]
    assert "testLeftMs" not in line and "openTest" not in kept
    assert dev_gg.post(DISMISS) == {"success": True}
    dev_gg.restart()
    assert dev_gg.get(SURVEY)["discovery"]["step"] == "idle", "put away for good"
    dev_gg.wait_settled()


def test_alarm_line_is_free_again_afterwards(dev_gg, discovered):
    """The gateway is not left transmitting: a line action is accepted - a stop, which changes nothing."""
    r = dev_gg.request("POST", "/rest/alarm-lines/do", json={"lineId": LINE, "action": "line-test-stop"})
    assert r.status_code == 200
    time.sleep(SENDING_S + 1.5)


def test_answer_outside_a_discovery_is_kept_and_announced(dev_gg, simulator, discovered):
    """The modules ask each other after every line test, whoever started it - the gateway keeps what it hears."""
    first = discovered["second"].data["discovery"]["lines"][0]
    with EventStream(dev_gg, "radio-survey") as events:
        time.sleep(1)
        t = time.time()
        simulator.send(sim.who_hears_me_response(LATER, TWO, CODE), "Survey: LATER hears TWO", settle=1)
        found = wait_for(lambda: survey_of(dev_gg)[0].get(sim.module_of(LATER)), timeout=15)
        changed = events.wait("radio-survey", lambda d: d.get("phase") == "changed", since=t, timeout=10)
    assert found is not None and hears(found) == [sim.module_of(TWO)]
    assert -110 < found["rssi"] < -10
    assert changed is not None and set(changed.data) == {"phase"}
    runs = [run for run in dev_gg.get(SURVEY)["runs"] if run["line"] == LINE]
    assert runs[0]["modules"] == first["modules"], "not counted to the test that is over"


def test_module_names_its_alarm_line_in_another_frame(dev_gg, simulator, discovered):
    """The answers to a question name no alarm line. The survey takes it from any other frame of a module it holds."""
    assert "line" not in module_now(dev_gg, UNKNOWN)
    simulator.send(sim.status_change(UNKNOWN, cleared_mask=sim.BATTERY_LOW, line=LINE, code=CODE),
                   "Survey: UNKNOWN names its line", settle=1)
    assert wait_for(lambda: module_now(dev_gg, UNKNOWN).get("line") == LINE, timeout=15)


def test_answer_to_a_signal_probe_gives_signal_and_alarm_line(dev_gg, simulator, discovered):
    """UNKNOWN was only reported so far. Its answer to a Signal Probe - whoever asked - is heard directly. What it
    tells about the probe is not taken: the probe was not Dev-GG's."""
    assert "rssi" not in module_now(dev_gg, UNKNOWN)
    simulator.send(sim.probe_response(UNKNOWN, line=LINE, code=CODE, level=OTHER_LEVEL),
                   "Survey: UNKNOWN answers a Signal Probe", settle=1)
    module = wait_for(lambda: (lambda m: m if "rssi" in m else None)(module_now(dev_gg, UNKNOWN)), timeout=15)
    assert module is not None
    assert -110 < module["rssi"] < -10 and module["line"] == LINE and module["code"] == CODE
    assert "gwRssi" not in module
    assert hears(module) == [sim.module_of(ONE)], "what it hears is kept"


def test_module_that_passes_a_packet_on_hears_its_sender(dev_gg, simulator, discovered):
    """A copy that went through one hand tells who received the original. One that went through two does not."""
    one, later = sim.module_of(ONE), sim.module_of(LATER)
    simulator.send(sim.status_change(ONE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=CODE, sender=later, hops=1),
                   "Survey: LATER passes a packet of ONE on", settle=1)
    assert wait_for(lambda: known_from(module_now(dev_gg, LATER), one) == 2, timeout=15)
    assert known_from(module_now(dev_gg, ONE), later) == 0, "nothing about the other direction"

    simulator.send(sim.status_change(TWO, cleared_mask=sim.BATTERY_LOW, line=LINE, code=CODE, sender=later, hops=2),
                   "Survey: LATER passes a copy of a packet of TWO on", settle=3)
    assert known_from(module_now(dev_gg, LATER), sim.module_of(TWO)) == 1, "still known from its answer only"


def test_reported_missing_ends_a_link_until_it_is_heard_again(dev_gg, simulator, discovered):
    unknown, later = sim.module_of(UNKNOWN), sim.module_of(LATER)
    simulator.send(sim.who_hears_me_response(UNKNOWN, LATER, CODE), "Survey: UNKNOWN hears LATER", settle=1)
    assert wait_for(lambda: known_from(module_now(dev_gg, UNKNOWN), later) == 1, timeout=15)

    with EventStream(dev_gg, "radio-survey") as events:
        time.sleep(1)
        t = time.time()
        simulator.send(sim.module_missing(unknown, later, line=LINE, code=CODE), "Survey: UNKNOWN misses LATER",
                       settle=1)
        assert wait_for(lambda: misses(module_now(dev_gg, UNKNOWN)) == [later], timeout=15)
        changed = events.wait("radio-survey", lambda d: d.get("phase") == "changed", since=t, timeout=10)
    module = module_now(dev_gg, UNKNOWN)
    assert later not in hears(module) and sim.module_of(ONE) in hears(module), "the other links stay"
    assert abs(module["misses"][0][1] - time.time()) < 600
    assert changed is not None

    simulator.send(sim.who_hears_me_response(UNKNOWN, LATER, CODE), "Survey: UNKNOWN hears LATER again", settle=1)
    assert wait_for(lambda: known_from(module_now(dev_gg, UNKNOWN), later) == 1, timeout=15)
    assert misses(module_now(dev_gg, UNKNOWN)) == []


def test_module_never_heard_can_be_reported_missing(dev_gg, simulator, discovered):
    unknown, later = sim.module_of(UNKNOWN), sim.module_of(LATER)
    assert known_from(module_now(dev_gg, LATER), unknown) == 0
    simulator.send(sim.module_missing(later, unknown, line=LINE, code=CODE), "Survey: LATER misses UNKNOWN", settle=1)
    assert wait_for(lambda: misses(module_now(dev_gg, LATER)) == [unknown], timeout=15)
    assert unknown not in hears(module_now(dev_gg, LATER))


def test_module_that_still_hears_the_missing_one_says_so(dev_gg, simulator, discovered):
    """The answer to a report: a link known from the radio link supervision, added to what was known before."""
    unknown, later = sim.module_of(UNKNOWN), sim.module_of(LATER)
    simulator.send(sim.module_present(unknown, later, line=LINE, code=CODE), "Survey: UNKNOWN hears LATER (supervision)",
                   settle=1)
    assert wait_for(lambda: known_from(module_now(dev_gg, UNKNOWN), later) == 1 | 4, timeout=15)
    assert misses(module_now(dev_gg, LATER)) == [unknown], "the report of the other one stays"


def test_survey_survives_a_restart(dev_gg, discovered):
    before, _ = survey_of(dev_gg)
    assert len(before) == 7
    assert "gwRssi" in before[sim.module_of(ONE)]
    dev_gg.restart()
    after, answer = survey_of(dev_gg)
    assert set(after) == set(before)
    for serial, module in before.items():
        assert hears(after[serial]) == hears(module), serial
        assert misses(after[serial]) == misses(module), serial
        assert [link[2] for link in after[serial]["hears"]] == [link[2] for link in module["hears"]], serial
        for key in ("rssi", "rssiTime", "gwRssi", "gwRssiTime", "line", "code"):
            assert after[serial].get(key) == module.get(key), (serial, key)
    assert [run for run in answer["runs"] if run["line"] == LINE], "the last test of the line is kept"
    assert answer["discovery"]["step"] == "idle" and "openTest" not in answer, "no test left open"
    dev_gg.wait_settled()


def test_forgotten_module_is_gone_with_its_links(dev_gg, discovered):
    with EventStream(dev_gg, "radio-survey") as events:
        time.sleep(1)
        t = time.time()
        assert dev_gg.post(FORGET, {"sn": sim.module_of(ONE)}) == {"success": True}
        changed = events.wait("radio-survey", lambda d: d.get("phase") == "changed", since=t, timeout=10)
    modules, _ = survey_of(dev_gg)
    assert sim.module_of(ONE) not in modules
    assert hears(modules[sim.module_of(TWO)]) == [sim.module_of(QUIET)]
    assert hears(modules[sim.module_of(UNKNOWN)]) == [sim.module_of(LATER)], "the links of the others stay"
    assert hears(modules[sim.module_of(LATER)]) == [sim.module_of(TWO)]
    assert misses(modules[sim.module_of(LATER)]) == [sim.module_of(UNKNOWN)]
    assert changed is not None


def test_line_test_goes_with_the_last_module_of_its_line(dev_gg, discovered):
    """The last case of the module: it forgets every module of the line."""
    def of_line():
        answer = dev_gg.get(SURVEY)
        return ([module["sn"] for module in answer["modules"] if module.get("line") == LINE],
                [run for run in answer["runs"] if run["line"] == LINE])

    serials, runs = of_line()
    assert len(serials) >= 2 and runs
    for serial in serials[:-1]:
        assert dev_gg.post(FORGET, {"sn": serial}) == {"success": True}
    assert of_line() == (serials[-1:], runs), "kept as long as a module of the line is left"
    assert dev_gg.post(FORGET, {"sn": serials[-1]}) == {"success": True}
    assert of_line() == ([], [])
