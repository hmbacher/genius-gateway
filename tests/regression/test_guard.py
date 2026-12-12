"""The safety rules themselves - no hardware needed."""
import pytest

from bench.env import BenchEnv, normalize_mac
from bench.guard import BenchError, ProdRadio, check_device_under_test, radio_tests_allowed

DEV = "AA:BB:CC:00:00:01"
PROD = "AA:BB:CC:00:00:02"


class FakeBroker:
    def __init__(self, status):
        self.status = status

    def gateway_status(self, mac):
        assert mac == normalize_mac(PROD)
        return self.status


def test_dev_gg_is_accepted():
    assert check_device_under_test(DEV, "aabbcc000001", PROD) == "aabbcc000001"


def test_prod_gg_is_refused_even_if_named_as_device_under_test():
    with pytest.raises(BenchError, match="Prod-GG"):
        check_device_under_test(PROD, PROD, PROD)


def test_unexpected_gateway_is_refused():
    with pytest.raises(BenchError, match="expects"):
        check_device_under_test("AA:BB:CC:00:00:03", DEV, PROD)


def test_gateway_without_mac_is_refused():
    with pytest.raises(BenchError, match="unknown device"):
        check_device_under_test("", DEV, PROD)


def test_device_under_test_must_be_named():
    with pytest.raises(BenchError, match="DEV_GG_MAC"):
        check_device_under_test(DEV, "", PROD)


@pytest.mark.parametrize("status, allowed", [("offline", True), ("online", False), (None, False)])
def test_radio_tests_need_prod_gg_proven_off(status, allowed):
    assert radio_tests_allowed(FakeBroker(status), PROD)[0] is allowed


def test_radio_tests_need_prod_gg_named():
    assert radio_tests_allowed(FakeBroker("offline"), "")[0] is False


# -- Prod-GG on, its radio switched off by the run --------------------------------------------------------


class FakeAnswer:
    def __init__(self, status_code, body=None):
        self.status_code, self._body = status_code, body

    def json(self):
        if self._body is None:
            raise ValueError("no JSON")
        return self._body


class FakeProdGG:
    """A gateway that can switch its radio off, as far as the gate uses it."""

    def __init__(self, mac=PROD, off=False, remaining=0, refuse=None, has_feature=True):
        self._mac, self.off, self.remaining = mac, off, remaining
        self.refuse, self.has_feature = refuse, has_feature
        self.requests = []

    def mac(self):
        return self._mac

    def _status(self):
        return {"state": "ok", "mode": "off" if self.off else "rx", "configured": True,
                "offRemaining": self.remaining if self.off else 0}

    def request(self, method, path, json=None, **kw):
        self.requests.append((method, path, json))
        if path == "/rest/cc1101/status":
            return FakeAnswer(200, self._status())
        assert (method, path) == ("POST", "/rest/cc1101/radio"), "nothing else is asked of Prod-GG"
        if not self.has_feature:
            return FakeAnswer(404)
        if json["on"] is False and self.refuse:
            return FakeAnswer(409, {"success": False, "reason": self.refuse})
        self.off, self.remaining = (not json["on"]), json.get("seconds", 0)
        return FakeAnswer(200, self._status())

    def get(self, path, **kw):
        return self.request("GET", path).json()

    def post(self, path, body=None, **kw):
        return self.request("POST", path, json=body).json()


def prod_radio(gateway):
    return ProdRadio(lambda: gateway, PROD)


def test_online_prod_gg_without_access_blocks_radio_tests():
    allowed, reason = radio_tests_allowed(FakeBroker("online"), PROD, None)
    assert allowed is False and "PROD_GG_URL" in reason


def test_online_prod_gg_gets_its_radio_switched_off():
    gg = FakeProdGG()
    radio = prod_radio(gg)
    allowed, reason = radio_tests_allowed(FakeBroker("online"), PROD, radio)
    assert allowed is True and "switched off" in reason
    assert gg.off and gg.remaining == ProdRadio.OFF_SECONDS
    assert radio.still_off() == (True, "")


def test_offline_prod_gg_is_not_contacted():
    gg = FakeProdGG()
    radio = prod_radio(gg)
    assert radio_tests_allowed(FakeBroker("offline"), PROD, radio)[0] is True
    assert gg.requests == [] and radio.switched_off is False
    assert radio.switch_on() is None and gg.requests == []


def test_wrong_gateway_behind_the_prod_address_is_not_switched():
    gg = FakeProdGG(mac=DEV)
    allowed, reason = radio_tests_allowed(FakeBroker("online"), PROD, prod_radio(gg))
    assert allowed is False and "not Prod-GG" in reason
    assert gg.requests == [], "nothing was sent to it"


def test_prod_gg_firmware_without_the_switch_blocks_radio_tests():
    allowed, reason = radio_tests_allowed(FakeBroker("online"), PROD, prod_radio(FakeProdGG(has_feature=False)))
    assert allowed is False and "firmware" in reason


def test_refusal_of_prod_gg_blocks_radio_tests():
    gg = FakeProdGG(refuse="A smoke detector is alarming.")
    allowed, reason = radio_tests_allowed(FakeBroker("online"), PROD, prod_radio(gg))
    assert allowed is False and "A smoke detector is alarming." in reason
    assert gg.off is False


def test_unreachable_prod_gg_blocks_radio_tests_without_naming_the_login():
    def connect():
        raise ConnectionError("http://admin:hunter2@192.0.2.9 refused")

    allowed, reason = radio_tests_allowed(FakeBroker("online"), PROD, ProdRadio(connect, PROD))
    assert allowed is False
    assert "hunter2" not in reason and "192.0.2.9" not in reason and "ConnectionError" in reason


def test_radio_switched_on_by_hand_stops_the_radio_tests():
    gg = FakeProdGG()
    radio = prod_radio(gg)
    radio_tests_allowed(FakeBroker("online"), PROD, radio)
    gg.off = False
    ok, reason = radio.still_off()
    assert ok is False and "on again" in reason
    assert gg.off is False, "the run does not switch it off a second time"


def test_time_is_renewed_when_it_runs_low():
    gg = FakeProdGG()
    radio = prod_radio(gg)
    radio_tests_allowed(FakeBroker("online"), PROD, radio)
    gg.remaining = ProdRadio.RENEW_BELOW - 1
    assert radio.still_off() == (True, "")
    assert gg.remaining == ProdRadio.OFF_SECONDS
    sent = len(gg.requests)
    assert radio.still_off() == (True, "")
    assert len(gg.requests) == sent + 1, "with enough time left only the status is read"


def test_radio_is_switched_on_after_the_run():
    gg = FakeProdGG()
    radio = prod_radio(gg)
    radio_tests_allowed(FakeBroker("online"), PROD, radio)
    assert radio.switch_on() is None
    assert gg.off is False


def test_radio_found_off_is_left_off():
    """Somebody switched it off before the run: the run takes its time, and does not switch it on."""
    gg = FakeProdGG(off=True, remaining=7000)
    radio = prod_radio(gg)
    assert radio_tests_allowed(FakeBroker("online"), PROD, radio)[0] is True
    assert radio.switch_on() is None
    assert gg.off is True


def test_failed_switch_on_is_reported():
    gg = FakeProdGG()
    radio = prod_radio(gg)
    radio_tests_allowed(FakeBroker("online"), PROD, radio)

    def broken(path, body=None, **kw):
        raise TimeoutError()

    gg.post = broken
    problem = radio.switch_on(attempts=1)
    assert problem and "comes back by itself" in problem


def test_bench_env_never_prints_secrets(tmp_path):
    f = tmp_path / "bench.env"
    f.write_text("DEV_GG_URL=http://192.0.2.1\nDEV_GG_PASSWORD=hunter2\nHA_TOKEN=abc.def\n", encoding="utf-8")
    env = BenchEnv(str(f))
    assert env["DEV_GG_PASSWORD"] == "hunter2"
    assert "hunter2" not in repr(env) and "abc.def" not in str(env)
    assert "http://192.0.2.1" in repr(env)


# -- frames the simulator may send ------------------------------------------------------------------------

from bench import simulator as sim  # noqa: E402


def test_frames_of_made_up_modules_on_a_made_up_line_may_be_sent():
    line, new_line = sim.testdata.TEST_LINE, sim.testdata.TEST_LINE + 1
    for frame in (sim.status_change(900201, set_mask=sim.ALARM), sim.supervision_series(sim.module_of(900202)),
                  sim.module_missing(sim.module_of(900202), sim.module_of(900201)),
                  sim.module_present(sim.module_of(900203), sim.module_of(900201)),
                  sim.probe_response(900201), sim.line_test(900201, line), sim.line_test(900201, line, sim.LINE_TEST_STOP),
                  sim.commissioning(900201, line, new_line), sim.who_hears_me_response(900201, 900202)):
        sim.check_frame(frame)


def test_question_who_hears_me_is_refused():
    """Real modules in range would answer it. The bench only sends the answer of a made-up module."""
    question = _changed(sim.who_hears_me_response(900201, 900202), sim.TYPE, bytes([0x00]))[:28]
    with pytest.raises(ValueError, match="family/type|alarm line"):
        sim.check_frame(question)


def test_answer_to_a_real_module_is_refused():
    answer = _changed(sim.who_hears_me_response(900201, 900202), sim.REQUESTER, (202374880).to_bytes(4, "big"))
    with pytest.raises(ValueError, match="only made-up modules"):
        sim.check_frame(answer)


def test_answer_of_a_real_module_is_refused():
    answer = _changed(sim.who_hears_me_response(900201, 900202), sim.ORIGIN_ID, (202374880).to_bytes(4, "big"))
    with pytest.raises(ValueError, match="radio module"):
        sim.check_frame(answer)


def test_frame_without_an_alarm_line_is_refused_unless_it_is_that_answer():
    with pytest.raises(ValueError, match="alarm line"):
        sim.check_frame(_changed(sim.line_test(900201, sim.testdata.TEST_LINE), sim.LINE_ID, b"\xff\xff\xff\xff"))


def test_signal_probe_itself_is_refused():
    """Real modules in range would answer it. The gateway sends it (Signal Probe), never the bench."""
    request = _changed(sim.probe_response(900201), sim.TYPE, bytes([0x06]))
    with pytest.raises(ValueError, match="family/type"):
        sim.check_frame(request)


def test_commissioning_for_a_real_line_is_refused():
    with pytest.raises(ValueError, match="commissioning for alarm line"):
        sim.check_frame(sim.commissioning(900201, sim.testdata.TEST_LINE, 195936478))


def _changed(frame, position, value):
    data = bytearray(frame)
    data[position:position + len(value)] = value
    return bytes(data)


@pytest.mark.parametrize("position, value, why", [
    (sim.LINE_ID, (195936478).to_bytes(4, "big"), "alarm line"),
    (sim.ORIGIN_ID, (202374880).to_bytes(4, "big"), "radio module"),
    (sim.SENDER_ID, (202374880).to_bytes(4, "big"), "radio module"),
    (sim.FAMILY, bytes([0x66]), "family"),
])
def test_other_frames_are_refused(position, value, why):
    with pytest.raises(ValueError, match=why):
        sim.check_frame(_changed(sim.status_change(900201, set_mask=sim.ALARM), position, value))


def test_supervision_report_about_a_real_module_is_refused():
    with pytest.raises(ValueError, match="names radio module"):
        sim.check_frame(sim.module_missing(sim.module_of(900202), 202374880))


def test_every_frame_gets_a_new_sequence_number():
    a, b = sim.status_change(900201, set_mask=sim.ALARM), sim.status_change(900201, set_mask=sim.ALARM)
    assert a != b and a[sim.SEQUENCE] != b[sim.SEQUENCE]


# -- the suite itself -------------------------------------------------------------------------------------


def test_no_two_test_files_have_the_same_name():
    """The folders of the suite are no packages: two test files of one name cannot be collected in one run,
    and a run of a single folder does not show it."""
    import collections
    import pathlib
    names = collections.Counter(p.name for p in pathlib.Path(__file__).parent.rglob("test_*.py"))
    assert [name for name, count in names.items() if count > 1] == []


def test_docs_name_every_test_file():
    """docs/development/testing.md gives an overview of the tests: every test file of the suite and every host
    test is named there, and nothing is named that does not exist."""
    import pathlib
    import re
    root = pathlib.Path(__file__).parent
    repo = root.parent.parent
    page = (repo / "docs" / "development" / "testing.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`((?:tests/native/)?test_\w+\.(?:py|cpp))`", page))
    there = {p.name for p in root.rglob("test_*.py")} | {"tests/native/" + p.name
                                                       for p in (repo / "tests" / "native").glob("test_*.cpp")}
    assert sorted(there - named) == [], "test files the overview does not name"
    assert sorted(named - there) == [], "the overview names test files that are not there"
