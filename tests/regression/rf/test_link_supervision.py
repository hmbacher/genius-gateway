"""Radio link supervision of FM Pro X modules: daily series, "module missing" reports, "present" answers.

Two made-up smoke detectors with FM Pro X modules - the one that goes missing and the one that reports it -
and two made-up modules that are not registered. The tests build on each other, with one restart.
"""
import datetime
import re
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.events import EventStream
from conftest import device_events, ha_entity, status_of, wait_for

MISSING, REPORTER = 900201, 900202
RM_MISSING, RM_REPORTER = sim.module_of(MISSING), sim.module_of(REPORTER)
RM_THIRD = sim.module_of(900203)    # not registered: a module that still hears the missing one
RM_UNKNOWN = sim.module_of(900299)  # not registered: a module the reporter misses as well
FLAG = sim.REPORTED_MISSING
SUPERVISION, STATUS_RESET = 4, 3


@pytest.fixture(scope="module")
def pair(made_up):
    made_up(testdata.detector(MISSING, "Regression Missing"))
    made_up(testdata.detector(REPORTER, "Regression Reporter"))
    time.sleep(3)


def runtime(dev_gg):
    return {e["id"]: e for e in dev_gg.get("/rest/gateway-devices/runtime")["devices"]}


def age(iso):
    t = datetime.datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    return time.time() - t.timestamp()


def is_time(state):
    return bool(state) and bool(re.match(r"20\d\d-\d\d-\d\dT", state))


def is_dbm(state):
    try:
        return -120 <= float(state) < 0
    except (TypeError, ValueError):
        return False


def ha_state(ha, device_id, obj, condition=None, timeout=20):
    """State of a detector's entity; with `condition`, wait until it holds."""
    entity = wait_for(lambda: ha_entity(ha, device_id, obj), timeout=timeout)
    assert entity, "Home Assistant has %s of %d" % (obj, device_id)
    end = time.time() + timeout
    while True:
        state = (ha.state(entity) or {}).get("state")
        if condition is None or condition(state) or time.time() >= end:
            return state
        time.sleep(1)


def flag(dev_gg, device_id):
    return status_of(dev_gg, device_id).get(FLAG)


# -- before anything was heard ----------------------------------------------------------------------------


def test_nothing_heard_yet(dev_gg, pair):
    heard = runtime(dev_gg)
    assert MISSING not in heard and REPORTER not in heard


@pytest.mark.ha
def test_link_entities_unavailable_until_heard(ha, pair):
    for device_id in (MISSING, REPORTER):
        assert ha_state(ha, device_id, "last_seen") == "unavailable"
        assert ha_state(ha, device_id, "signal_strength") == "unavailable"


# -- daily series -----------------------------------------------------------------------------------------


def test_series_gives_last_seen_and_signal(dev_gg, simulator, pair):
    events_before = len(device_events(dev_gg, REPORTER))
    simulator.send(sim.supervision_series(RM_REPORTER), "Supervision series (made-up 70900202)")
    entry = wait_for(lambda: runtime(dev_gg).get(REPORTER))
    assert entry, "the reporter was heard"
    assert age(entry["lastSeen"]) < 30
    assert isinstance(entry["rssi"], int) and -120 <= entry["rssi"] < 0 and entry["rssiTime"]
    assert MISSING not in runtime(dev_gg)
    assert len(device_events(dev_gg, REPORTER)) == events_before, "a series changes no activity log"
    assert not status_of(dev_gg, REPORTER), "a series changes no status"


def test_series_is_announced_as_runtime_event(dev_gg, simulator, pair):
    """device-runtime carries the detectors whose values changed, as GET /runtime has them."""
    with EventStream(dev_gg, "device-runtime") as stream:
        time.sleep(1)
        t = time.time()
        simulator.send(sim.supervision_series(RM_REPORTER), "Supervision series again (made-up 70900202)")
        event = stream.wait("device-runtime", lambda d: any(x["id"] == REPORTER for x in d["devices"]), since=t,
                            timeout=20)
    assert event is not None, "device-runtime after the series"
    sent = {x["id"]: x for x in event.data["devices"]}
    assert MISSING not in sent, "only what changed"
    assert sent[REPORTER] == runtime(dev_gg)[REPORTER], "the values of the REST snapshot"


@pytest.mark.ha
def test_series_reaches_home_assistant(ha, pair):
    assert is_time(ha_state(ha, REPORTER, "last_seen", is_time))
    assert is_dbm(ha_state(ha, REPORTER, "signal_strength", is_dbm))
    assert ha_state(ha, MISSING, "last_seen") == "unavailable", "the module not heard stays unavailable"


# -- "module missing" -------------------------------------------------------------------------------------


def test_module_missing_sets_the_status(dev_gg, simulator, pair):
    simulator.send(sim.module_missing(RM_REPORTER, RM_MISSING), "Module missing (made-up 70900201)")
    state = wait_for(lambda: (flag(dev_gg, MISSING) or {}).get("active"))
    assert state is True, "reported missing"
    assert flag(dev_gg, MISSING)["source"] == SUPERVISION
    last = device_events(dev_gg, MISSING)[-1]
    assert (last["type"], last.get("set"), last.get("cause")) == (SUPERVISION, FLAG, RM_REPORTER), "names the reporter"
    reporter_last = device_events(dev_gg, REPORTER)[-1]
    assert (reporter_last["type"], reporter_last.get("cause")) == (SUPERVISION, RM_MISSING)
    assert not reporter_last.get("set")
    assert not status_of(dev_gg, REPORTER), "the reporter gets no status of its own"
    assert MISSING not in runtime(dev_gg), "a report about a module is no sign of it"


@pytest.mark.ha
def test_module_missing_reaches_home_assistant(ha, pair):
    assert ha_state(ha, MISSING, "radio_fault", lambda s: s == "on") == "on"


def test_the_same_report_again_adds_nothing(dev_gg, simulator, pair):
    counts = (len(device_events(dev_gg, MISSING)), len(device_events(dev_gg, REPORTER)))
    simulator.send(sim.module_missing(RM_REPORTER, RM_MISSING), "Module missing again", settle=6)
    assert (len(device_events(dev_gg, MISSING)), len(device_events(dev_gg, REPORTER))) == counts


def test_report_about_an_unknown_module(dev_gg, simulator, pair):
    devices_before = len(dev_gg.devices())
    events_before = len(device_events(dev_gg, REPORTER))
    simulator.send(sim.module_missing(RM_REPORTER, RM_UNKNOWN), "Module missing (unknown made-up module)")
    assert wait_for(lambda: len(device_events(dev_gg, REPORTER)) == events_before + 1)
    assert device_events(dev_gg, REPORTER)[-1].get("cause") == RM_UNKNOWN
    assert len(dev_gg.devices()) == devices_before, "no device is added for an unknown module"


# -- "present" --------------------------------------------------------------------------------------------


def test_present_ends_the_report(dev_gg, simulator, pair):
    events_before = len(device_events(dev_gg, MISSING))
    simulator.send(sim.module_present(RM_THIRD, RM_MISSING), "Module present (made-up 70900201)")
    assert wait_for(lambda: (flag(dev_gg, MISSING) or {}).get("active") is False), "no longer reported missing"
    last = device_events(dev_gg, MISSING)[-1]
    assert len(device_events(dev_gg, MISSING)) == events_before + 1
    assert (last["type"], last.get("cleared"), last.get("cause")) == (SUPERVISION, FLAG, RM_THIRD)
    assert MISSING not in runtime(dev_gg), "heard by another module is not heard by the gateway"


@pytest.mark.ha
def test_present_leaves_the_radio_state_unknown(ha, pair):
    """The radio link of the module itself was never reported: unknown, not OK."""
    assert ha_state(ha, MISSING, "radio_fault", lambda s: s == "unavailable") == "unavailable"


def test_reported_again(dev_gg, simulator, pair):
    simulator.send(sim.module_missing(RM_REPORTER, RM_MISSING), "Module missing once more")
    assert wait_for(lambda: (flag(dev_gg, MISSING) or {}).get("active") is True)


# -- restart ----------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def restarted(dev_gg, pair):
    before = {d: (dev_gg.device(d).get("status"), device_events(dev_gg, d)) for d in (MISSING, REPORTER)}
    dev_gg.restart()
    time.sleep(20)
    return before


def test_status_and_log_survive_a_restart(dev_gg, restarted):
    assert {d: (dev_gg.device(d).get("status"), device_events(dev_gg, d)) for d in (MISSING, REPORTER)} == restarted


def test_last_seen_does_not_survive_a_restart(dev_gg, restarted):
    heard = runtime(dev_gg)
    assert MISSING not in heard and REPORTER not in heard


@pytest.mark.ha
def test_home_assistant_after_the_restart(ha, restarted):
    assert ha_state(ha, REPORTER, "last_seen", lambda s: s == "unavailable") == "unavailable"
    assert ha_state(ha, REPORTER, "signal_strength") == "unavailable"
    assert ha_state(ha, MISSING, "radio_fault", lambda s: s == "on") == "on"


# -- heard again ------------------------------------------------------------------------------------------


def test_heard_again_through_another_module(dev_gg, simulator, restarted):
    simulator.send(sim.supervision_series(RM_MISSING, sender=RM_REPORTER), "Series of 70900201, relayed")
    assert wait_for(lambda: (flag(dev_gg, MISSING) or {}).get("active") is False), "missing ended - also after a restart"
    last = device_events(dev_gg, MISSING)[-1]
    assert (last["type"], last.get("cleared")) == (SUPERVISION, FLAG) and not last.get("set")
    heard = runtime(dev_gg)
    assert heard[MISSING].get("lastSeen") and "rssi" not in heard[MISSING], "relayed: last seen without a signal value"
    assert "rssi" in heard[REPORTER], "the module that transmitted gets the signal value"


@pytest.mark.ha
def test_relayed_frame_in_home_assistant(ha, restarted):
    assert ha_state(ha, MISSING, "radio_fault", lambda s: s == "unavailable") == "unavailable", "unknown, not OK"
    assert is_time(ha_state(ha, MISSING, "last_seen", is_time))
    assert ha_state(ha, MISSING, "signal_strength") == "unavailable"


def test_heard_directly(dev_gg, simulator, restarted):
    simulator.send(sim.supervision_series(RM_MISSING), "Series of 70900201, direct")
    entry = wait_for(lambda: (lambda e: e if e and "rssi" in e else None)(runtime(dev_gg).get(MISSING)))
    assert entry and entry.get("rssiTime"), "heard directly: signal value"


# -- Reset Status ------------------------------------------------------------------------------------------


def test_reset_status(dev_gg, simulator, restarted):
    simulator.send(sim.module_missing(RM_REPORTER, RM_MISSING), "Module missing before the reset")
    assert wait_for(lambda: (flag(dev_gg, MISSING) or {}).get("active") is True)
    dev_gg.post("/rest/gateway-devices/device/reset-status", {"id": MISSING})
    assert FLAG not in status_of(dev_gg, MISSING), "reported missing is gone"
    assert device_events(dev_gg, MISSING)[-1]["type"] == STATUS_RESET


@pytest.mark.ha
def test_reset_status_in_home_assistant(ha, restarted):
    assert ha_state(ha, MISSING, "radio_fault", lambda s: s == "unavailable") == "unavailable", "unknown, not OK"
