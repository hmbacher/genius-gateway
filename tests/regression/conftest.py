"""Fixtures and rules of the regression suite - see README.md."""
import hashlib
import os
import re

import pytest
import requests

from bench.broker import Broker
from bench.env import REPO_ROOT, BenchEnv, find_env_file
from bench.gateway import Gateway
from bench.guard import BenchError, check_device_under_test, radio_tests_allowed

# What the run was made against - shown in the summary and written to the JUnit report.
RUN_INFO = {}


def pytest_addoption(parser):
    group = parser.getgroup("genius gateway test bench")
    group.addoption("--bench-env", help="File with the access data of the test bench (default: $GG_TEST_ENV, "
                                        "then .gg-test.env in the repository root)")
    group.addoption("--expect-version", help="Firmware version Dev-GG must run, e.g. 1.6.1")
    group.addoption("--firmware-bin", help="The firmware file under test; its MD5 goes into the report")
    group.addoption("--release", action="store_true",
                    help="Release run: a stage that cannot run (radio tests while Prod-GG is on) fails instead of "
                         "being skipped")


def pytest_configure(config):
    path = config.getoption("--firmware-bin")
    if path:
        with open(path, "rb") as f:
            RUN_INFO["firmware file"] = "%s (md5 %s)" % (os.path.basename(path), hashlib.md5(f.read()).hexdigest())


def pytest_collection_modifyitems(items):
    """The safety rules and the bench checks run first: a run on a bench that is not ready stops early."""
    def stage(item):
        if item.path.name == "test_guard.py":
            return 0
        return 1 if item.get_closest_marker("bench") else 2

    items.sort(key=stage)


def pytest_terminal_summary(terminalreporter):
    if RUN_INFO:
        terminalreporter.section("test bench")
        for key, value in RUN_INFO.items():
            terminalreporter.write_line("%-16s %s" % (key, value))


# -- bench ------------------------------------------------------------------------------------------


@pytest.fixture(scope="session")
def bench_env(pytestconfig):
    path = find_env_file(pytestconfig.getoption("--bench-env"))
    if not path:
        pytest.exit("No bench file found (--bench-env, $GG_TEST_ENV or .gg-test.env) - see tests/regression/README.md",
                    returncode=3)
    return BenchEnv(path)


@pytest.fixture(scope="session")
def broker(bench_env):
    return Broker(bench_env["MQTT_HOST"], bench_env.get("MQTT_PORT"), bench_env.get("MQTT_USER"),
                  bench_env.get("MQTT_PASSWORD"))


@pytest.fixture(scope="session")
def dev_gg(bench_env, record_testsuite_property):
    """Dev-GG, signed in as administrator. The identity check runs before any test touches it."""
    base = bench_env.url("DEV_GG_URL", "GG_URL")
    try:
        gg = Gateway(base, bench_env.first("DEV_GG_USER", "GG_USER"), bench_env.first("DEV_GG_PASSWORD", "GG_PASSWORD"))
        mac = check_device_under_test(gg.mac(), bench_env.get("DEV_GG_MAC"), bench_env.get("PROD_GG_MAC"))
    except BenchError as e:
        pytest.exit("Bench check failed: %s" % e, returncode=3)
    except requests.RequestException as e:
        pytest.exit("Dev-GG (%s) is not reachable: %s" % (base, type(e).__name__), returncode=3)

    status = gg.system_status()
    RUN_INFO["Dev-GG"] = "%s (MAC %s)" % (base, mac)
    RUN_INFO["firmware"] = "%s, target %s" % (status.get("firmware_version"), status.get("build_target"))
    for key in ("Dev-GG", "firmware", "firmware file"):
        if key in RUN_INFO:
            record_testsuite_property(key, RUN_INFO[key])
    gg.mac_id = mac
    return gg


@pytest.fixture(scope="session")
def guest_gg(bench_env, dev_gg):
    """Dev-GG, signed in as the non-admin factory user. Its password is taken from factory_settings.ini."""
    ini = open(os.path.join(REPO_ROOT, "factory_settings.ini"), encoding="utf-8").read()

    def factory(key):
        return re.search(key + r'=\\?"([^"\\]*)', ini).group(1)

    return Gateway(dev_gg.base, factory("FACTORY_GUEST_USERNAME"), factory("FACTORY_GUEST_PASSWORD"))


@pytest.fixture(scope="session")
def anonymous_gg(dev_gg):
    """Dev-GG without a login."""
    return dev_gg.anonymous()


# -- radio tests need Prod-GG off --------------------------------------------------------------------


@pytest.fixture(scope="session")
def _radio_gate(bench_env, broker):
    allowed, reason = radio_tests_allowed(broker, bench_env.get("PROD_GG_MAC"))
    RUN_INFO["radio tests"] = "allowed - " + reason if allowed else "NOT RUN - " + reason
    return allowed, reason


@pytest.fixture(autouse=True)
def _enforce_radio_gate(request):
    if request.node.get_closest_marker("rf") is None:
        return
    allowed, reason = request.getfixturevalue("_radio_gate")
    if allowed:
        return
    if request.config.getoption("--release"):
        pytest.fail("Radio tests cannot run: " + reason, pytrace=False)
    pytest.skip("Radio tests cannot run: " + reason)
