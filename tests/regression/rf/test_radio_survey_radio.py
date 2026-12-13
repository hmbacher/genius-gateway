"""The radio survey with frames over the air: a guided line test of a made-up alarm line, and what the gateway
takes from the answers radio modules give each other afterwards ("who hears me?").

Dev-GG transmits here: the start and the stop of a line test on one made-up alarm line. The answers come from
the simulator, each of a made-up radio module to another made-up one - never the question itself, which real
modules in range would answer. Real modules that happen to talk during the test are counted by the gateway as
well: counts are compared as "at least", and only the made-up modules are looked at.

What the survey takes from other frames comes after the line test: a status change that a module passes on, and
the reports of the radio link supervision - one module misses another, one still hears it.

The made-up modules are taken out of the survey afterwards. The survey of Dev-GG is not cleared.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.cleanup import forget_made_up_modules, made_up_in_survey
from bench.events import EventStream
from conftest import wait_for

SURVEY = "/rest/radio-survey"
RUN, STOP, CLEAR, FORGET = SURVEY + "/run", SURVEY + "/run/stop", SURVEY + "/clear", SURVEY + "/forget"
PROBE = "/rest/config-check-probe"
ONE, TWO, UNKNOWN, LATER = 900271, 900272, 900273, 900274
LINE = testdata.TEST_LINE + 0x1B
CODE = testdata.line_code("B", 2)
SENDING_S = 3.1  # the transmission window of a line test action


def survey_of(dev_gg):
    """(modules by serial number, the whole answer) - made-up modules only."""
    answer = dev_gg.get(SURVEY)
    return {m["sn"]: m for m in answer["modules"] if sim.is_made_up_module(m["sn"])}, answer


def hears(module):
    return sorted(link[0] for link in module["hears"] if sim.is_made_up_module(link[0]))


def misses(module):
    return sorted(link[0] for link in module.get("misses", []) if sim.is_made_up_module(link[0]))


def known_from(module, serial):
    """What the link to `serial` is known from (1 answer to a question, 2 passed-on packet, 4 supervision), 0: no link."""
    return next((link[2] for link in module["hears"] if link[0] == serial), 0)


def module_now(dev_gg, device_id):
    return survey_of(dev_gg)[0][sim.module_of(device_id)]


def phase(events, name, since=0.0, timeout=15):
    return events.wait("radio-survey", lambda d: d.get("phase") == name, since=since, timeout=timeout)


@pytest.fixture(scope="module")
def line(dev_gg, made_up):
    """Two registered made-up smoke detectors and their made-up alarm line."""
    assert made_up_in_survey(dev_gg) == [], "made-up radio modules left in the survey by an earlier test"
    made_up(testdata.detector(ONE, "Regression Survey One", line_id=LINE))
    made_up(testdata.detector(TWO, "Regression Survey Two", line_id=LINE))
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Regression Survey", LINE, code=CODE)])
    time.sleep(2)
    yield LINE
    forget_made_up_modules(dev_gg)


@pytest.fixture(scope="module")
def guided(dev_gg, simulator, line):
    """A guided line test with the answers of three made-up modules, ended early."""
    with EventStream(dev_gg, "radio-survey") as events:
        time.sleep(1)  # the subscription is in before the test starts
        t = time.time()
        r = dev_gg.request("POST", RUN, json={"lineId": LINE})
        assert r.status_code == 202, r.status_code
        first = phase(events, "running", since=t)
        again = dev_gg.request("POST", RUN, json={"lineId": LINE})
        probe = dev_gg.request("POST", PROBE)
        if probe.status_code == 202:
            dev_gg.post(PROBE + "/cancel")
        clear = dev_gg.request("POST", CLEAR).status_code
        time.sleep(SENDING_S + 1.5)  # the start of the line test is out
        state_early = dev_gg.get(SURVEY)["run"]

        # ONE and TWO hear each other; UNKNOWN hears ONE, its answer reaching the gateway by way of TWO
        simulator.send(sim.who_hears_me_response(ONE, TWO, CODE), "Survey: ONE hears TWO", settle=1)
        simulator.send(sim.who_hears_me_response(TWO, ONE, CODE), "Survey: TWO hears ONE", settle=1)
        simulator.send(sim.who_hears_me_response(UNKNOWN, ONE, CODE, sender=sim.module_of(TWO)),
                       "Survey: UNKNOWN hears ONE (passed on)", settle=1)
        wait_for(lambda: len(survey_of(dev_gg)[0]) == 3 and len(hears(survey_of(dev_gg)[0][sim.module_of(UNKNOWN)])) == 1,
                 timeout=15)
        progress = [e.data for e in events.since(t, "radio-survey") if e.data.get("phase") == "running"]
        during, answer_during = survey_of(dev_gg)

        stop_at = time.time()
        assert dev_gg.post(STOP) == {"success": True}
        done = phase(events, "done", since=t, timeout=40)
        took = (done.time - stop_at) if done else None
        time.sleep(1)
        after, answer_after = survey_of(dev_gg)
        late = [e.data for e in events.since(done.time + 0.5 if done else t, "radio-survey")
                if e.data.get("phase") == "running"]
    return {"accepted": r.json(), "first": first, "again": again, "probe": probe.status_code, "clear": clear,
            "state_early": state_early, "progress": progress, "during": during, "answer_during": answer_during,
            "done": done, "took": took, "after": after, "answer_after": answer_after, "late": late, "started": t}


def test_line_test_is_accepted_and_announced(guided):
    assert guided["accepted"] == {"success": True, "lineId": LINE, "durationMs": 90000}
    first = guided["first"]
    assert first is not None, "the first event comes with the start"
    assert first.data["lineId"] == LINE and first.data["durationMs"] == 90000
    assert first.data["elapsedMs"] < 3000


def test_nothing_else_starts_while_it_runs(guided):
    assert guided["again"].status_code == 409 and "already running" in guided["again"].json()["reason"]
    assert guided["probe"] == 409, "no Signal Probe during the line test"
    assert guided["clear"] == 409, "the survey is not cleared under a running test"


def test_survey_says_that_it_runs(guided):
    state = guided["state_early"]
    assert state["active"] is True and state["lineId"] == LINE and state["durationMs"] == 90000
    assert 3000 < state["elapsedMs"] < 30000


def test_progress_comes_every_second_and_counts_up(guided):
    progress = guided["progress"]
    assert len(progress) >= 8
    elapsed = [p["elapsedMs"] for p in progress]
    assert elapsed == sorted(elapsed)
    steps = [b - a for a, b in zip(elapsed, elapsed[1:])]
    assert all(600 < step < 2500 for step in steps), steps
    assert [p["modules"] for p in progress] == sorted(p["modules"] for p in progress)
    assert progress[0]["modules"] <= progress[-1]["modules"] and progress[-1]["modules"] >= 3
    assert progress[-1]["links"] >= 3


def test_answers_tell_who_hears_whom(guided):
    one, two, unknown = (guided["during"][sim.module_of(d)] for d in (ONE, TWO, UNKNOWN))
    assert hears(one) == [sim.module_of(TWO)]
    assert hears(two) == [sim.module_of(ONE)]
    assert hears(unknown) == [sim.module_of(ONE)]


def test_gateway_keeps_how_well_it_heard_the_modules_it_heard_itself(guided):
    one, two, unknown = (guided["during"][sim.module_of(d)] for d in (ONE, TWO, UNKNOWN))
    for module in (one, two):
        assert -110 < module["rssi"] < -10
        assert abs(module["rssiTime"] - time.time()) < 600
        assert module["code"] == CODE, "the line setting the module names in its answer"
    assert "rssi" not in unknown and "rssiTime" not in unknown, "an answer that was passed on says nothing about it"
    assert "code" not in unknown


def test_times_are_the_time_of_the_test(guided):
    for module in guided["during"].values():
        assert abs(module["seen"] - guided["started"]) < 120
        for _, when, source in module["hears"]:
            assert abs(when - guided["started"]) < 120
            assert source == 1, "known from an answer to the question"


def test_stop_ends_the_test_on_air_and_says_what_was_heard(guided):
    done = guided["done"]
    assert done is not None, "the test ends when asked to"
    assert done.data["stopSent"] is True
    assert done.data["lineId"] == LINE and done.data["modules"] >= 3 and done.data["links"] >= 3
    assert done.data["elapsedMs"] < 60000, "ended early, not after the full time"
    assert SENDING_S - 0.5 < guided["took"] < 12, "the stop is on air before the test is reported as done"
    assert guided["late"] == [], "no progress after the end"


def test_test_is_remembered_with_its_alarm_line(guided):
    answer = guided["answer_after"]
    assert answer["run"] == {"active": False}
    runs = [run for run in answer["runs"] if run["line"] == LINE]
    assert len(runs) == 1
    assert runs[0]["modules"] == guided["done"].data["modules"] and runs[0]["links"] == guided["done"].data["links"]
    assert abs(runs[0]["time"] - time.time()) < 600


def test_alarm_line_is_free_again_afterwards(dev_gg, guided):
    """The gateway is not left transmitting: a line action is accepted - a stop, which changes nothing."""
    r = dev_gg.request("POST", "/rest/alarm-lines/do", json={"lineId": LINE, "action": "line-test-stop"})
    assert r.status_code == 200
    time.sleep(SENDING_S + 1.5)


def test_answer_outside_a_guided_test_is_kept_and_announced(dev_gg, simulator, guided):
    """The modules ask each other after every line test, whoever started it - the gateway keeps what it hears."""
    with EventStream(dev_gg, "radio-survey") as events:
        time.sleep(1)
        t = time.time()
        simulator.send(sim.who_hears_me_response(LATER, TWO, CODE), "Survey: LATER hears TWO", settle=1)
        found = wait_for(lambda: survey_of(dev_gg)[0].get(sim.module_of(LATER)), timeout=15)
        changed = phase(events, "changed", since=t, timeout=10)
    assert found is not None and hears(found) == [sim.module_of(TWO)]
    assert -110 < found["rssi"] < -10
    assert changed is not None and set(changed.data) == {"phase"}
    runs = [run for run in dev_gg.get(SURVEY)["runs"] if run["line"] == LINE]
    assert runs[0]["modules"] == guided["done"].data["modules"], "not counted to the test that is over"


def test_module_names_its_alarm_line_in_another_frame(dev_gg, simulator, guided):
    """The answers name no alarm line. The survey takes it from any other frame of a module it holds."""
    assert "line" not in guided["after"][sim.module_of(ONE)]
    simulator.send(sim.status_change(ONE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=CODE),
                   "Survey: ONE names its line", settle=1)
    assert wait_for(lambda: survey_of(dev_gg)[0][sim.module_of(ONE)].get("line") == LINE, timeout=15)


def test_answer_to_a_signal_probe_gives_signal_and_alarm_line(dev_gg, simulator, guided):
    """UNKNOWN was only reported so far. Its answer to a Signal Probe - whoever asked - is heard directly."""
    assert "rssi" not in survey_of(dev_gg)[0][sim.module_of(UNKNOWN)]
    simulator.send(sim.probe_response(UNKNOWN, line=LINE, code=CODE), "Survey: UNKNOWN answers a Signal Probe", settle=1)
    module = wait_for(lambda: (lambda m: m if "rssi" in m else None)(survey_of(dev_gg)[0][sim.module_of(UNKNOWN)]),
                      timeout=15)
    assert module is not None
    assert -110 < module["rssi"] < -10 and module["line"] == LINE and module["code"] == CODE
    assert hears(module) == [sim.module_of(ONE)], "what it hears is kept"


def test_module_that_passes_a_packet_on_hears_its_sender(dev_gg, simulator, guided):
    """A copy that went through one hand tells who received the original. One that went through two does not."""
    one, later = sim.module_of(ONE), sim.module_of(LATER)
    simulator.send(sim.status_change(ONE, cleared_mask=sim.BATTERY_LOW, line=LINE, code=CODE, sender=later, hops=1),
                   "Survey: LATER passes a packet of ONE on", settle=1)
    assert wait_for(lambda: known_from(module_now(dev_gg, LATER), one) == 2, timeout=15)
    assert known_from(module_now(dev_gg, ONE), later) == 0, "nothing about the other direction"

    simulator.send(sim.status_change(TWO, cleared_mask=sim.BATTERY_LOW, line=LINE, code=CODE, sender=later, hops=2),
                   "Survey: LATER passes a copy of a packet of TWO on", settle=3)
    assert known_from(module_now(dev_gg, LATER), sim.module_of(TWO)) == 1, "still known from its answer only"


def test_reported_missing_ends_a_link_until_it_is_heard_again(dev_gg, simulator, guided):
    unknown, later = sim.module_of(UNKNOWN), sim.module_of(LATER)
    simulator.send(sim.who_hears_me_response(UNKNOWN, LATER, CODE), "Survey: UNKNOWN hears LATER", settle=1)
    assert wait_for(lambda: known_from(module_now(dev_gg, UNKNOWN), later) == 1, timeout=15)

    with EventStream(dev_gg, "radio-survey") as events:
        time.sleep(1)
        t = time.time()
        simulator.send(sim.module_missing(unknown, later, line=LINE, code=CODE), "Survey: UNKNOWN misses LATER",
                       settle=1)
        assert wait_for(lambda: misses(module_now(dev_gg, UNKNOWN)) == [later], timeout=15)
        changed = phase(events, "changed", since=t, timeout=10)
    module = module_now(dev_gg, UNKNOWN)
    assert later not in hears(module) and sim.module_of(ONE) in hears(module), "the other links stay"
    assert abs(module["misses"][0][1] - time.time()) < 600
    assert changed is not None

    simulator.send(sim.who_hears_me_response(UNKNOWN, LATER, CODE), "Survey: UNKNOWN hears LATER again", settle=1)
    assert wait_for(lambda: known_from(module_now(dev_gg, UNKNOWN), later) == 1, timeout=15)
    assert misses(module_now(dev_gg, UNKNOWN)) == []


def test_module_never_heard_can_be_reported_missing(dev_gg, simulator, guided):
    unknown, later = sim.module_of(UNKNOWN), sim.module_of(LATER)
    assert known_from(module_now(dev_gg, LATER), unknown) == 0
    simulator.send(sim.module_missing(later, unknown, line=LINE, code=CODE), "Survey: LATER misses UNKNOWN", settle=1)
    assert wait_for(lambda: misses(module_now(dev_gg, LATER)) == [unknown], timeout=15)
    assert unknown not in hears(module_now(dev_gg, LATER))


def test_module_that_still_hears_the_missing_one_says_so(dev_gg, simulator, guided):
    """The answer to a report: a link known from the radio link supervision, added to what was known before."""
    unknown, later = sim.module_of(UNKNOWN), sim.module_of(LATER)
    simulator.send(sim.module_present(unknown, later, line=LINE, code=CODE), "Survey: UNKNOWN hears LATER (supervision)",
                   settle=1)
    assert wait_for(lambda: known_from(module_now(dev_gg, UNKNOWN), later) == 1 | 4, timeout=15)
    assert misses(module_now(dev_gg, LATER)) == [unknown], "the report of the other one stays"


def test_survey_survives_a_restart(dev_gg, guided):
    before, _ = survey_of(dev_gg)
    assert len(before) == 4
    dev_gg.restart()
    after, answer = survey_of(dev_gg)
    assert set(after) == set(before)
    for serial, module in before.items():
        assert hears(after[serial]) == hears(module), serial
        assert misses(after[serial]) == misses(module), serial
        assert [link[2] for link in after[serial]["hears"]] == [link[2] for link in module["hears"]], serial
        for key in ("rssi", "rssiTime", "line", "code"):
            assert after[serial].get(key) == module.get(key), (serial, key)
    assert [run for run in answer["runs"] if run["line"] == LINE], "the last test of the line is kept"
    dev_gg.wait_settled()


def test_forgotten_module_is_gone_with_its_links(dev_gg, guided):
    with EventStream(dev_gg, "radio-survey") as events:
        time.sleep(1)
        t = time.time()
        assert dev_gg.post(FORGET, {"sn": sim.module_of(ONE)}) == {"success": True}
        changed = phase(events, "changed", since=t, timeout=10)
    modules, _ = survey_of(dev_gg)
    assert sim.module_of(ONE) not in modules
    assert hears(modules[sim.module_of(TWO)]) == []
    assert hears(modules[sim.module_of(UNKNOWN)]) == [sim.module_of(LATER)], "the links of the others stay"
    assert hears(modules[sim.module_of(LATER)]) == [sim.module_of(TWO)]
    assert misses(modules[sim.module_of(LATER)]) == [sim.module_of(UNKNOWN)]
    assert changed is not None
