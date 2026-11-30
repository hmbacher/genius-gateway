"""The safety rules themselves - no hardware needed."""
import pytest

from bench.env import BenchEnv, normalize_mac
from bench.guard import BenchError, check_device_under_test, radio_tests_allowed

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
                  sim.commissioning(900201, line, new_line)):
        sim.check_frame(frame)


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
