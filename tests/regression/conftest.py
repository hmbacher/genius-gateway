"""Fixtures and rules of the regression suite - see README.md."""
import hashlib
import os
import re
import time

import pytest
import requests

from bench import testdata
from bench.broker import Broker
from bench.env import REPO_ROOT, BenchEnv, find_env_file
from bench.gateway import Gateway
from bench.guard import BenchError, check_device_under_test, radio_tests_allowed
from bench.homeassistant import HomeAssistant
from bench.snapshot import gateway_configuration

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
    """The safety rules and the bench checks run first - a run on a bench that is not ready stops early -
    and the check that nothing was left behind runs last."""
    def stage(item):
        if item.path.name == "test_guard.py":
            return 0
        if item.path.name == "test_left_as_found.py":
            return 9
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
    """Dev-GG, signed in as administrator. The identity check runs before any test touches it, and its
    configuration is recorded as `found` for the final check."""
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
    gg.found = gateway_configuration(gg)
    return gg


@pytest.fixture(scope="session")
def guest_gg(dev_gg):
    """Dev-GG, signed in as the non-admin factory user. Its password is taken from factory_settings.ini."""
    ini = open(os.path.join(REPO_ROOT, "factory_settings.ini"), encoding="utf-8").read()

    def factory(key):
        return re.search(key + r'=\\?"([^"\\]*)', ini).group(1)

    return Gateway(dev_gg.base, factory("FACTORY_GUEST_USERNAME"), factory("FACTORY_GUEST_PASSWORD"))


@pytest.fixture(scope="session")
def anonymous_gg(dev_gg):
    """Dev-GG without a login."""
    return dev_gg.anonymous()


@pytest.fixture(scope="session")
def ha_or_none(bench_env):
    """Home Assistant if the bench has one, else None. Its inventory is recorded as `found`."""
    if not (bench_env.get("HA_URL") and bench_env.get("HA_TOKEN")):
        return None
    ha = HomeAssistant(bench_env.url("HA_URL"), bench_env["HA_TOKEN"])
    ha.found = ha.genius_inventory()
    return ha


@pytest.fixture(scope="session")
def ha(ha_or_none):
    if ha_or_none is None:
        pytest.skip("no Home Assistant on the bench (HA_URL, HA_TOKEN)")
    return ha_or_none


# -- made-up smoke detectors --------------------------------------------------------------------------


@pytest.fixture
def test_detectors(dev_gg, ha_or_none):
    """Add made-up smoke detectors: add(device_id, location, **kw) -> the detector as sent.
    They are deleted afterwards, together with the Home Assistant areas their locations created."""
    added = []

    def add(device_id, location, **kw):
        device = testdata.detector(device_id, location, **kw)
        dev_gg.put_device(device)
        added.append(device)
        return device

    yield add
    remove_test_data(dev_gg, ha_or_none, [d["location"] for d in added])


def remove_test_data(dev_gg, ha, locations=()):
    """Delete every made-up smoke detector and the made-up alarm line from Dev-GG, and Home Assistant
    areas that did not exist before the run and carry one of `locations`."""
    removed = False
    for device in dev_gg.devices():
        if testdata.is_test_device(device["id"]):
            dev_gg.delete_device(device["id"])
            removed = True
    lines = dev_gg.lines()
    if any(line["id"] == testdata.TEST_LINE for line in lines):
        dev_gg.set_lines([line for line in lines if line["id"] != testdata.TEST_LINE])
        removed = True
    if ha is not None and locations:
        if removed:
            time.sleep(3)  # Home Assistant drops the devices first; an area with devices is not "left behind" yet
        for area_id, name in ha.areas_by_id().items():
            if area_id not in ha.found["areas"] and name in locations:
                ha.delete_area(area_id)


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
