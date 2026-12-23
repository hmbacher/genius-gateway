"""Signal Probe (ConfigCheckProbe survey): the gateway asks every radio module in range to answer. The answers
of made-up modules come from the simulator: a registered one gets its signal strength stored, an unregistered
one is listed as discovered, a registered one that does not answer is marked out of range after a full
survey. Stop and cancel.

Real modules in range answer as well. They are left out before anything is compared - their data is never
part of an assertion. Hans 2026-11-29: the Signal Probe may be sent (D2).
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.events import EventStream
from conftest import wait_for

PROBE = "/rest/config-check-probe"
KNOWN, UNKNOWN, SILENT = 900295, 900294, 900297
LINE = 0x7E57A1A3
CODE = testdata.line_code("A", 3)
LEVEL = -57  # how well KNOWN heard the probe, as its answer tells
MADE_UP = {sim.module_of(KNOWN), sim.module_of(UNKNOWN), sim.module_of(SILENT)}


def made_up_only(responders):
    """{serial: responder} of the made-up modules - the real ones are dropped unseen."""
    return {r["sn"]: r for r in responders if r["sn"] in MADE_UP}


def phase(events, name, since=0.0, timeout=15):
    return events.wait("config-check-probe", lambda d: d.get("phase") == name, since=since, timeout=timeout)


@pytest.fixture(scope="module")
def detectors(made_up):
    made_up(testdata.detector(KNOWN, "Regression Probe Known", line_id=LINE))
    made_up(testdata.detector(SILENT, "Regression Probe Silent", line_id=LINE))
    time.sleep(2)


@pytest.fixture(scope="module")
def stopped_survey(dev_gg, simulator, detectors):
    """A survey with the answers of a registered and an unregistered made-up module, stopped early."""
    with EventStream(dev_gg, "config-check-probe") as events:
        time.sleep(1)  # the subscription is in before the survey starts
        t = time.time()
        r = dev_gg.request("POST", PROBE)
        assert r.status_code == 202, r.status_code
        started = phase(events, "started", since=t)
        again = dev_gg.request("POST", PROBE).status_code
        time.sleep(4)  # the gateway's own sweep (about 3 s) is over
        simulator.send(sim.probe_response(KNOWN, line=LINE, code=CODE, level=LEVEL), "Probe answer (registered made-up)",
                       settle=1)
        simulator.send(sim.probe_response(UNKNOWN, line=LINE, code=CODE), "Probe answer (unregistered made-up)",
                       settle=1)
        live = wait_for(lambda: made_up_only([e.data["responder"] for e in events.since(t, "config-check-probe")
                                              if e.data.get("phase") == "responder"]) or None, timeout=15)
        wait_for(lambda: len(made_up_only([e.data["responder"] for e in events.since(t, "config-check-probe")
                                           if e.data.get("phase") == "responder"])) == 2, timeout=10)
        stop_at = time.time()
        assert dev_gg.post(PROBE + "/stop")["success"] is True
        done = phase(events, "done", since=t, timeout=10)
        responder_events = [e.data for e in events.since(t, "config-check-probe") if e.data.get("phase") == "responder"]
    return {"accepted": r.json(), "started": started, "again": again, "live": live, "stop_at": stop_at,
            "done": done, "responder_events": responder_events}


def test_survey_is_accepted_and_announced(stopped_survey):
    accepted, started = stopped_survey["accepted"], stopped_survey["started"]
    assert accepted["success"] is True and accepted["windowMs"] > 30000
    assert started is not None
    assert (started.data["sweepId"], started.data["windowMs"]) == (accepted["sweepId"], accepted["windowMs"])


def test_second_survey_is_refused_while_one_runs(stopped_survey):
    assert stopped_survey["again"] == 409


def test_answers_are_reported_as_they_come(stopped_survey):
    sweep = stopped_survey["accepted"]["sweepId"]
    events = {e["responder"]["sn"]: e for e in stopped_survey["responder_events"] if e["responder"]["sn"] in MADE_UP}
    assert set(events) == {sim.module_of(KNOWN), sim.module_of(UNKNOWN)}
    assert events[sim.module_of(KNOWN)]["known"] is True and events[sim.module_of(UNKNOWN)]["known"] is False
    for event in events.values():
        assert event["sweepId"] == sweep
        r = event["responder"]
        assert (r["lineId"], r["groupLine"], r["status"]) == (LINE, sim.PROBE_BYTE_30, 0)
        assert -120 <= r["rssi"] < 0
    assert events[sim.module_of(KNOWN)]["responder"]["gwRssi"] == LEVEL, "how well it heard the probe"
    assert "gwRssi" not in events[sim.module_of(UNKNOWN)]["responder"], "an answer that does not tell"


def test_stop_ends_the_survey_with_its_answers(stopped_survey):
    done = stopped_survey["done"]
    assert done is not None, "phase done after the stop"
    assert done.time - stopped_survey["stop_at"] < 2, "within about 250 ms"
    data = done.data
    assert data["stopped"] is True and data["sweepId"] == stopped_survey["accepted"]["sweepId"]
    assert data["responderCount"] == len(data["responders"])
    assert set(made_up_only(data["responders"])) == {sim.module_of(KNOWN), sim.module_of(UNKNOWN)}
    assert set(made_up_only(data["discovered"])) == {sim.module_of(UNKNOWN)}, "only the unregistered one"
    assert data["knownUpdated"] >= 1


def test_registered_module_gets_its_signal_stored(dev_gg, stopped_survey):
    stored = dev_gg.device(KNOWN)["radioModule"]
    best = made_up_only(stopped_survey["done"].data["responders"])[sim.module_of(KNOWN)]["rssi"]
    assert stored["rssi"] == best and stored.get("lastRangeTest")
    silent = dev_gg.device(SILENT)["radioModule"]
    assert not silent.get("lastRangeTest"), "a stopped survey marks no module out of range"


def test_discovered_modules_can_be_read_later(dev_gg, guest_gg, stopped_survey):
    for gg in (dev_gg, guest_gg):
        r = gg.get(PROBE + "/discovered")
        assert r["sweepId"] == stopped_survey["accepted"]["sweepId"] and r["active"] is False
        assert set(made_up_only(r["discovered"])) == {sim.module_of(UNKNOWN)}


def test_cancel_discards_the_survey(dev_gg, stopped_survey):
    with EventStream(dev_gg, "config-check-probe") as events:
        time.sleep(1)  # the subscription is in before the survey starts
        t = time.time()
        assert dev_gg.request("POST", PROBE).status_code == 202
        assert phase(events, "started", since=t) is not None
        time.sleep(2)
        assert dev_gg.post(PROBE + "/cancel")["success"] is True
        assert phase(events, "cancelled", since=t, timeout=10) is not None
        time.sleep(3)
        assert phase(events, "done", since=t, timeout=1) is None, "no done after a cancel"
    r = dev_gg.get(PROBE + "/discovered")
    assert set(made_up_only(r["discovered"])) == {sim.module_of(UNKNOWN)}, "the last finished survey stays"


def test_sweep_is_no_alarm_line_action(dev_gg, stopped_survey):
    """Up to v1.7.0 every sweep ended with 'alarm-line-action-finished': the Alarm Lines page announced an
    action nobody had started, and the MQTT state of the last line action was published again."""
    with EventStream(dev_gg, "config-check-probe", "alarm-line-action-finished") as events:
        time.sleep(1)  # the subscription is in before the survey starts
        t = time.time()
        assert dev_gg.request("POST", PROBE).status_code == 202
        assert phase(events, "started", since=t) is not None
        time.sleep(5)  # the gateway's own sweep (about 3 s) is over
        assert dev_gg.post(PROBE + "/cancel")["success"] is True
        assert phase(events, "cancelled", since=t, timeout=10) is not None
        assert not events.since(t, "alarm-line-action-finished"), "a sweep ended as an alarm line action"


def test_full_survey_marks_the_silent_module_out_of_range(dev_gg, stopped_survey):
    """Run to its end (about a minute): a registered module that did not answer is marked as out of range."""
    with EventStream(dev_gg, "config-check-probe") as events:
        time.sleep(1)  # the subscription is in before the survey starts
        t = time.time()
        r = dev_gg.request("POST", PROBE)
        assert r.status_code == 202
        done = phase(events, "done", since=t, timeout=r.json()["windowMs"] / 1000 + 20)
    assert done is not None and done.data["stopped"] is False
    silent = dev_gg.device(SILENT)["radioModule"]
    assert silent.get("lastRangeTest") and silent.get("rssi", 0) == 0, "included in the survey, did not answer"
