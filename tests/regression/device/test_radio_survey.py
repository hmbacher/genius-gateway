"""The radio survey over REST (GET /rest/radio-survey and its POST endpoints): what the answer holds, who may
change it, the arrangement of the map - stored, limited, kept over a restart - and what is refused.

Nothing is transmitted: a discovery is only asked for with a body the gateway refuses or for an alarm line
it does not have. The survey of Dev-GG holds what it heard of real radio modules; that is never part of
an assertion and never cleared. The arrangement and the lock are put back as they were found. What the
gateway takes from radio frames is in rf/test_radio_survey_radio.py.
"""
import time

import pytest

from bench import testdata
from bench.events import EventStream
from bench.simulator import is_made_up_module, module_of

pytestmark = pytest.mark.device

SURVEY = "/rest/radio-survey"
DISCOVERY = SURVEY + "/discovery"
LINES, CANCEL = DISCOVERY + "/lines", DISCOVERY + "/cancel"
END_TEST, DISMISS = DISCOVERY + "/end-test", DISCOVERY + "/dismiss"
AT_REST = ("idle", "done", "cancelled", "failed", "alarm", "interrupted")  # no discovery under way
POSITIONS, CLEAR, FORGET = SURVEY + "/positions", SURVEY + "/clear", SURVEY + "/forget"
REFUSED = (401, 403)
GATEWAY_SN = 0xFFFFFFFE
MAX_PLACES = 160
A, B, C = module_of(900281), module_of(900282), module_of(900283)
NO_LINE = testdata.TEST_LINE + 0x1F  # a made-up alarm line Dev-GG does not have


def places(gg):
    return {p["sn"]: (p["x"], p["y"]) for p in gg.get(SURVEY)["positions"]}


def made_up_places(gg):
    return {sn: place for sn, place in places(gg).items() if is_made_up_module(sn)}


def put_back(gg, found):
    gg.post(POSITIONS, {"reset": True, "locked": found["locked"]})
    stored = found["positions"]
    for i in range(0, len(stored), 40):
        gg.post(POSITIONS, {"positions": stored[i:i + 40]})


@pytest.fixture(scope="module")
def found(dev_gg):
    """The survey as the tests of this file find it; arrangement and lock are put back afterwards."""
    survey = dev_gg.get(SURVEY)
    assert not any(is_made_up_module(p["sn"]) for p in survey["positions"]), "places of made-up modules left behind"
    yield survey
    put_back(dev_gg, survey)
    now = dev_gg.get(SURVEY)
    assert sorted(map(str, now["positions"])) == sorted(map(str, survey["positions"]))
    assert now["locked"] == survey["locked"]


# -- reading ------------------------------------------------------------------------------------------


def test_answer_holds_the_survey_and_nothing_else(found):
    assert sorted(set(found) - {"openTest"}) == ["discovery", "full", "limits", "locked", "modules", "positions",
                                                 "runs", "version"]
    assert found["version"] == 1
    assert found["limits"] == {"modules": 128, "links": 2048}
    assert isinstance(found["locked"], bool) and isinstance(found["full"], bool)
    assert found["discovery"]["step"] in AT_REST
    assert isinstance(found["discovery"]["id"], int)


def test_modules_are_well_formed(found):
    """Whatever Dev-GG heard so far: every entry is a radio module with what the reference says."""
    serials = [m["sn"] for m in found["modules"]]
    assert len(serials) == len(set(serials)) <= found["limits"]["modules"]
    links = 0
    for module in found["modules"]:
        assert set(module) <= {"sn", "line", "code", "rssi", "rssiTime", "gwRssi", "gwRssiTime", "seen", "asked",
                               "hears", "misses"}, module["sn"]
        assert 0 < module["sn"] < 0xFFFFFFFE
        assert isinstance(module["seen"], int) and isinstance(module["hears"], list)
        assert ("rssi" in module) == ("rssiTime" in module)
        assert ("gwRssi" in module) == ("gwRssiTime" in module)
        for key in ("rssi", "gwRssi"):
            if key in module:
                assert -130 < module[key] < 0, key
        assert 0 < module.get("asked", 1) <= 255, "left out while the module was not heard asking"
        for heard, when, how in module["hears"]:
            assert heard in serials and heard != module["sn"], "a link is kept between modules of the survey"
            assert isinstance(when, int)
            assert 1 <= how <= 7, "known from an answer (1), a passed-on packet (2), a present answer (4)"
        missed = [entry[0] for entry in module.get("misses", [])]
        for missing, when in module.get("misses", []):
            assert missing in serials and missing != module["sn"]
            assert isinstance(when, int)
        assert not set(missed) & {heard for heard, _, _ in module["hears"]}, "a module is heard or missed, not both"
        links += len(module["hears"]) + len(module.get("misses", []))
    assert links <= found["limits"]["links"]


def test_only_an_administrator_reads_it(guest_gg, anonymous_gg):
    """Like the page."""
    assert guest_gg.request("GET", SURVEY).status_code in REFUSED
    assert anonymous_gg.request("GET", SURVEY).status_code in REFUSED


def test_changes_are_reported_to_administrators_only(dev_gg, guest_gg, found):
    """A place of a made-up module set and forgotten again: the survey changed, the event follows within
    about two seconds - for the administrator, not for the other user, whose connection works otherwise."""
    with EventStream(dev_gg, "radio-survey") as admin, EventStream(guest_gg, "radio-survey", "rssi") as guest:
        time.sleep(1)  # both subscriptions are taken
        t = time.time()
        dev_gg.post(POSITIONS, {"positions": [{"sn": A, "x": 21, "y": 22}]})
        assert dev_gg.post(FORGET, {"sn": A}) == {"success": True}
        changed = admin.wait("radio-survey", since=t, timeout=10)
        assert changed is not None and changed.data == {"phase": "changed"}
        assert guest.wait("rssi", timeout=5) is not None, "the connection itself works"
        time.sleep(1)
        assert not guest.since(t, "radio-survey"), "reported to a user who is no administrator"
    assert made_up_places(dev_gg) == {}


# -- rights -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("path, body", [
    (POSITIONS, {"positions": [{"sn": A, "x": 1, "y": 1}]}), (POSITIONS, {"locked": True}),
    (FORGET, {"sn": A}), (DISCOVERY, {"lines": [NO_LINE]}), (LINES, {"lines": []}), (CANCEL, None),
    (END_TEST, {"lineId": NO_LINE}), (DISMISS, None),
])
def test_only_an_administrator_changes_it(dev_gg, guest_gg, anonymous_gg, found, path, body):
    for gateway in (anonymous_gg, guest_gg):
        assert gateway.request("POST", path, json=body).status_code in REFUSED
    now = dev_gg.get(SURVEY)
    assert made_up_places(dev_gg) == {} and now["locked"] == found["locked"]
    assert now["discovery"]["step"] in AT_REST


def test_only_an_administrator_clears_it(dev_gg, guest_gg, anonymous_gg):
    """Clearing takes no body: were it wrongly accepted, the survey of Dev-GG would be gone - so the survey
    is compared afterwards."""
    before = dev_gg.get(SURVEY)
    for gateway in (anonymous_gg, guest_gg):
        assert gateway.request("POST", CLEAR).status_code in REFUSED
    after = dev_gg.get(SURVEY)
    assert {m["sn"] for m in before["modules"]} <= {m["sn"] for m in after["modules"]}
    assert len(after["runs"]) >= len(before["runs"])


# -- the arrangement of the map -----------------------------------------------------------------------


def test_places_are_stored_changed_and_added(dev_gg, found):
    assert dev_gg.post(POSITIONS, {"positions": [{"sn": A, "x": 140, "y": -85}, {"sn": B, "x": -20, "y": 300}]}) \
        == {"success": True}
    assert made_up_places(dev_gg) == {A: (140, -85), B: (-20, 300)}
    dev_gg.post(POSITIONS, {"positions": [{"sn": A, "x": 7, "y": 8}, {"sn": C, "x": 0, "y": 0}]})
    assert made_up_places(dev_gg) == {A: (7, 8), B: (-20, 300), C: (0, 0)}, "places not named keep their value"


def test_gateway_has_a_place_too(dev_gg, found):
    before = places(dev_gg).get(GATEWAY_SN)
    dev_gg.post(POSITIONS, {"positions": [{"sn": GATEWAY_SN, "x": -33, "y": 44}]})
    assert places(dev_gg)[GATEWAY_SN] == (-33, 44)
    if before is not None:
        dev_gg.post(POSITIONS, {"positions": [{"sn": GATEWAY_SN, "x": before[0], "y": before[1]}]})


def test_places_are_limited_to_the_range_of_the_map(dev_gg, found):
    dev_gg.post(POSITIONS, {"positions": [{"sn": A, "x": 99999, "y": -99999}]})
    assert made_up_places(dev_gg)[A] == (32767, -32768)


@pytest.mark.parametrize("entry", [
    {"sn": A, "x": 5}, {"sn": A, "x": "5", "y": 5}, {"x": 5, "y": 5}, {"sn": 0, "x": 5, "y": 5},
    {"sn": 0xFFFFFFFF, "x": 5, "y": 5}, {"sn": -1, "x": 5, "y": 5}, "A", None,
])
def test_place_that_makes_no_sense_is_left_out(dev_gg, found, entry):
    dev_gg.post(POSITIONS, {"positions": [{"sn": A, "x": 1, "y": 2}]})
    before = places(dev_gg)
    r = dev_gg.request("POST", POSITIONS, json={"positions": [entry, {"sn": B, "x": 3, "y": 4}]})
    assert r.status_code == 200
    after = places(dev_gg)
    assert after[B] == (3, 4), "the entries next to it are stored"
    assert {sn: place for sn, place in after.items() if sn != B} == {sn: p for sn, p in before.items() if sn != B}


@pytest.mark.parametrize("body", [[], "places", 5, None])
def test_body_that_is_no_object_is_refused(dev_gg, found, body):
    assert dev_gg.request("POST", POSITIONS, json=body).status_code == 400


def test_more_places_than_the_survey_holds_are_refused_in_one_request(dev_gg, found):
    before = places(dev_gg)
    too_many = [{"sn": 70900200 + i % 100, "x": i, "y": i} for i in range(MAX_PLACES + 1)]
    r = dev_gg.request("POST", POSITIONS, json={"positions": too_many})
    assert r.status_code == 400 and r.json()["success"] is False
    assert places(dev_gg) == before, "nothing of the request is stored"


def test_place_that_did_not_move_is_accepted_when_every_place_is_taken(dev_gg, found):
    """The page sends a place again when its copy differs from the gateway's - another browser moved it, for
    example. With every place taken that is no new place; the limits test of 2026-12-14 found it refused as
    one (507)."""
    taken = places(dev_gg)
    free = [sn for sn in range(70900200, 70900500) if sn not in taken]
    fill = [{"sn": sn, "x": n, "y": -n} for n, sn in enumerate(free[:MAX_PLACES - len(taken)])]
    try:
        for i in range(0, len(fill), 40):
            dev_gg.post(POSITIONS, {"positions": fill[i:i + 40]})
        assert len(places(dev_gg)) == MAX_PLACES
        assert dev_gg.request("POST", POSITIONS, json={"positions": fill[:40]}).status_code == 200
        moved = dict(fill[0], x=fill[0]["x"] + 1)
        assert dev_gg.request("POST", POSITIONS, json={"positions": [moved]}).status_code == 200
        assert places(dev_gg)[moved["sn"]] == (moved["x"], moved["y"])
        another = free[len(fill)]
        r = dev_gg.request("POST", POSITIONS, json={"positions": [{"sn": another, "x": 1, "y": 1}]})
        assert r.status_code == 507, "no room for a new place"
        assert another not in places(dev_gg)
    finally:
        put_back(dev_gg, found)


def test_lock_is_stored_on_its_own(dev_gg, found):
    dev_gg.post(POSITIONS, {"positions": [{"sn": A, "x": 11, "y": 12}]})
    for locked in (True, False, True):
        dev_gg.post(POSITIONS, {"locked": locked})
        now = dev_gg.get(SURVEY)
        assert now["locked"] is locked
        assert made_up_places(dev_gg)[A] == (11, 12), "the lock leaves the places alone"
    assert dev_gg.request("POST", POSITIONS, json={"locked": "yes"}).status_code == 200
    assert dev_gg.get(SURVEY)["locked"] is True, "a lock that is no true or false is left out"


def test_arrangement_and_lock_survive_a_restart(dev_gg, found):
    """Asked for right after the change: a restart writes what is pending first."""
    dev_gg.post(POSITIONS, {"positions": [{"sn": A, "x": -501, "y": 502}, {"sn": B, "x": 61, "y": -62}],
                            "locked": True})
    modules_before = {m["sn"] for m in dev_gg.get(SURVEY)["modules"]}
    dev_gg.restart()
    after = dev_gg.get(SURVEY)
    assert after["locked"] is True
    stored = {p["sn"]: (p["x"], p["y"]) for p in after["positions"]}
    assert stored[A] == (-501, 502) and stored[B] == (61, -62)
    assert modules_before <= {m["sn"] for m in after["modules"]}, "the radio modules of the survey are kept"
    dev_gg.wait_settled()


def test_reset_discards_every_place_and_takes_new_ones_in_the_same_request(dev_gg, found):
    dev_gg.post(POSITIONS, {"positions": [{"sn": A, "x": 1, "y": 1}, {"sn": B, "x": 2, "y": 2}]})
    dev_gg.post(POSITIONS, {"reset": True, "positions": [{"sn": C, "x": 9, "y": 9}]})
    assert places(dev_gg) == {C: (9, 9)}
    dev_gg.post(POSITIONS, {"reset": True})
    assert places(dev_gg) == {}
    put_back(dev_gg, found)


# -- what is refused ----------------------------------------------------------------------------------


@pytest.mark.parametrize("body", [[], "lines", 5, None, {"lines": "A"}, {"lines": []}, {"lines": ["A"]},
                                  {"lines": [0]}, {"lines": [0xFFFFFFFF]}, {"lines": [-5]},
                                  {"lines": list(range(NO_LINE, NO_LINE + 17))}])
def test_discovery_without_proper_alarm_lines_is_refused(dev_gg, body):
    """{} starts one with a Signal Probe: never sent here. Anything else must name alarm lines."""
    r = dev_gg.request("POST", DISCOVERY, json=body)
    assert r.status_code in (400, 404)
    if body is not None:  # without a body the web server refuses it before the gateway sees it
        assert r.json()["success"] is False
    assert dev_gg.get(SURVEY)["discovery"]["step"] in AT_REST


def test_discovery_of_an_alarm_line_nobody_knows_is_refused(dev_gg):
    """Neither the gateway nor the survey knows the line: the gateway tests its own alarm lines only, nothing is
    sent."""
    assert not any(line["id"] == NO_LINE for line in dev_gg.lines())
    assert not any(m.get("line") == NO_LINE for m in dev_gg.get(SURVEY)["modules"])
    before = dev_gg.get(SURVEY)["discovery"]
    r = dev_gg.request("POST", DISCOVERY, json={"lines": [NO_LINE]})
    assert r.status_code == 409 and "not registered" in r.json()["reason"]
    time.sleep(1)
    now = dev_gg.get(SURVEY)
    assert now["discovery"] == before
    assert not any(run["line"] == NO_LINE for run in now["runs"])


def test_choice_of_alarm_lines_is_refused_while_no_discovery_waits_for_it(dev_gg):
    r = dev_gg.request("POST", LINES, json={"lines": []})
    assert r.status_code == 409 and "does not wait" in r.json()["reason"]
    for body in ([], None, {"lines": "A"}):
        assert dev_gg.request("POST", LINES, json=body).status_code == 400


def test_cancelling_a_discovery_that_does_not_run_changes_nothing(dev_gg):
    before = dev_gg.get(SURVEY)
    assert dev_gg.post(CANCEL) == {"success": True}
    after = dev_gg.get(SURVEY)
    assert after["discovery"] == before["discovery"] and after["runs"] == before["runs"]


@pytest.mark.parametrize("body", [{}, {"lineId": "A"}, [], None])
def test_ending_a_line_test_without_an_alarm_line_is_refused(dev_gg, body):
    r = dev_gg.request("POST", END_TEST, json=body)
    assert r.status_code == 400
    if body is not None:  # without a body the web server refuses it before the gateway sees it
        assert r.json()["success"] is False


def test_ending_a_line_test_the_gateway_did_not_start_is_refused(dev_gg):
    """Only a test the gateway started and could not end is ended here: nothing is sent for another line."""
    r = dev_gg.request("POST", END_TEST, json={"lineId": NO_LINE})
    assert r.status_code == 404 and r.json()["success"] is False


def test_result_of_a_discovery_is_put_away_when_read(dev_gg):
    assert dev_gg.post(DISMISS) == {"success": True}
    now = dev_gg.get(SURVEY)
    assert set(now["discovery"]) == {"id", "step"} and now["discovery"]["step"] == "idle"
    assert "openTest" not in now

@pytest.mark.parametrize("body", [{}, {"sn": "A"}, {"sn": -1}, []])
def test_forgetting_without_a_serial_number_is_refused(dev_gg, body):
    r = dev_gg.request("POST", FORGET, json=body)
    assert r.status_code == 400 and r.json()["success"] is False


def test_forgetting_a_radio_module_takes_its_place_with_it(dev_gg, found):
    """Dev-GG never heard the made-up module: all the survey has of it is its place on the map."""
    assert not any(m["sn"] == C for m in dev_gg.get(SURVEY)["modules"])
    dev_gg.post(POSITIONS, {"positions": [{"sn": C, "x": 21, "y": 22}]})
    assert dev_gg.post(FORGET, {"sn": C}) == {"success": True}
    assert C not in places(dev_gg)
    r = dev_gg.request("POST", FORGET, json={"sn": C})
    assert r.status_code == 404 and r.json()["success"] is False, "nothing left of it to forget"
