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
