"""Fixtures and rules of the regression suite - see README.md."""
import hashlib
import os
import re
import time

import pytest
import requests

from bench import haid, testdata
from bench.broker import Broker
from bench.cleanup import leftovers_of_made_up_devices, remove_test_data
from bench.env import REPO_ROOT, BenchEnv, find_env_file
from bench import adoption
from bench.gateway import Gateway
from bench.guard import BenchError, ProdRadio, check_device_under_test, radio_tests_allowed
from bench.homeassistant import HomeAssistant
from bench.run import BACKUP_DIR, REPORTS_DIR, RUN_INFO, shown_at_once
from bench.seriallog import NoSerialLog, SerialLog
from bench.simulator import Simulator
from bench.snapshot import backup, gateway_configuration, restore



def pytest_addoption(parser):
    group = parser.getgroup("genius gateway test bench")
    group.addoption("--bench-env", help="File with the access data of the test bench (default: $GG_TEST_ENV, "
                                        "then .gg-test.env in the repository root)")
    group.addoption("--expect-version", help="Firmware version Dev-GG must run, e.g. 1.6.1")
    group.addoption("--firmware-bin", help="The firmware file under test; its MD5 goes into the report")
    group.addoption("--upgrade-from", default="1.4.0,1.5.0,1.6.0,1.7.0",
                    help="Old releases the upgrade stage starts from, separated by commas "
                         "(default: 1.4.0,1.5.0,1.6.0,1.7.0)")
    group.addoption("--github-update-to", default="1.7.0",
                    help="Release the gateway is told to download from GitHub and install by itself "
                         "(default: 1.7.0)")
    group.addoption("--profile", choices=("quick", "full", "release"), default="full",
                    help="quick: without the radio stage, the upgrade stage and the tests marked slow - for a "
                         "check during development. full (default): every stage; one that cannot run is "
                         "skipped. release: every stage; one that cannot run (radio tests while Prod-GG "
                         "listens, the upgrade stage without firmware file or serial port) fails")
    group.addoption("--release", action="store_true", help="The same as --profile=release")
    group.addoption("--ui-base", help="Address the tests of the web interface open in place of Dev-GG's own, "
                                      "e.g. http://localhost:5173 of a vite dev server that passes the "
                                      "requests on to Dev-GG: a change of the interface is checked without "
                                      "a build. Not for a release run")


def _keep_awake(on):
    """Windows: no sleep while the suite runs - a sleeping PC looks like a device that stopped answering."""
    if os.name != "nt":
        return
    import ctypes
    es_continuous, es_system_required = 0x80000000, 0x00000001
    ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | (es_system_required if on else 0))


def pytest_unconfigure(config):
    _keep_awake(False)


def pytest_configure(config):
    _keep_awake(True)
    shown_at_once(config.pluginmanager.getplugin("capturemanager"))
    path = config.getoption("--firmware-bin")
    if path:
        with open(path, "rb") as f:
            md5 = hashlib.md5(f.read()).hexdigest()
        RUN_INFO["firmware file"] = "%s (md5 %s)" % (os.path.basename(path), md5)
        # The upgrade stage uploads the MD5 file beside the firmware first, as a user does. The gateway takes
        # exactly the 32 characters and nothing else: a line end in the file made every upload of a complete
        # run fail after three hours (2026-12-23). So the file is looked at before anything runs.
        md5_file = os.path.splitext(path)[0] + ".md5"
        if os.path.isfile(md5_file):
            with open(md5_file, "rb") as f:
                written = f.read()
            if written != md5.encode():
                raise pytest.UsageError(
                    "%s does not hold exactly the MD5 of the firmware file (%d bytes, expected the 32 characters %s)"
                    % (md5_file, len(written), md5))


def release_run(config):
    """A release run: a stage that cannot run fails instead of being skipped."""
    return config.getoption("--release") or config.getoption("--profile") == "release"


QUICK_LEAVES_OUT = ("rf", "upgrade", "slow")


def pytest_collection_modifyitems(config, items):
    """The quick profile leaves out the radio stage, the upgrade stage and the slow tests. The safety rules
    and the bench checks run first - a run on a bench that is not ready stops early - and the check that
    nothing was left behind runs last."""
    # A test that sends frames is a radio test wherever its file is: a registered alarm line needs the
    # adoption, and the adoption needs the start of a test on the air
    for item in items:
        if "simulator" in getattr(item, "fixturenames", ()) and item.get_closest_marker("rf") is None:
            item.add_marker(pytest.mark.rf)
    if config.getoption("--profile") == "quick" and not config.getoption("--release"):
        left_out = [item for item in items if any(item.get_closest_marker(m) for m in QUICK_LEAVES_OUT)]
        if left_out:
            config.hook.pytest_deselected(items=left_out)
            items[:] = [item for item in items if item not in left_out]
        RUN_INFO["profile"] = "quick - %d tests of the radio stage, the upgrade stage and the slow ones left out" \
            % len(left_out)
    else:
        RUN_INFO["profile"] = "release" if release_run(config) else "full"

    def stage(item):
        if item.path.name in ("test_guard.py", "test_snapshot.py"):
            return 0
        if item.path.name == "test_left_as_found.py":
            return 9
        if item.get_closest_marker("upgrade"):
            return 8  # the device runs another firmware meanwhile: after everything else
        return 1 if item.get_closest_marker("bench") else 2

    items.sort(key=stage)


def pytest_sessionfinish(session):
    """A run after which the device under test had to be repaired is never a successful run."""
    if ("RESTORED" in RUN_INFO or "RESTORE FAILED" in RUN_INFO) and session.exitstatus == 0:
        session.exitstatus = 1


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
def serial_log(bench_env):
    """The serial log of Dev-GG for the whole run, in reports/ - if the bench names its serial port."""
    port = bench_env.first("DEV_GG_SERIAL_PORT", "GG_SERIAL_PORT")
    if not port:
        yield NoSerialLog()
        return
    os.makedirs(REPORTS_DIR, exist_ok=True)
    log = SerialLog(port, os.path.join(REPORTS_DIR, "serial-%s.log" % time.strftime("%Y%m%d-%H%M%S"))).start()
    RUN_INFO["serial log"] = log.path
    yield log
    log.stop()


@pytest.fixture(autouse=True)
def _mark_test_in_serial_log(request):
    """Every test that talks to Dev-GG leaves its name in the serial log."""
    if "dev_gg" in request.fixturenames:
        request.getfixturevalue("serial_log").note("test " + request.node.nodeid)


@pytest.fixture(scope="session")
def dev_gg(bench_env, broker, serial_log, ha_or_none, record_testsuite_property):
    """Dev-GG, signed in as administrator. The identity check runs before any test touches it. Its smoke
    detectors, alarm lines and settings are saved to a file first. After the last test - once Dev-GG answers
    again, should it have stopped - made-up test data and its broker leftovers are removed, and whatever of
    the saved configuration is missing is put back."""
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
    haid.GATEWAY = mac
    saved, path = backup(gg, BACKUP_DIR, "dev-gg-%s" % mac)
    RUN_INFO["backup"] = path
    gg.found = gateway_configuration(gg)
    yield gg

    try:
        waited = gg.wait_until_answering(timeout=600)
        if waited > 10:
            RUN_INFO["Dev-GG waited"] = "Dev-GG answered only after %.0f s at the end of the run" % waited
        remove_test_data(gg, ha_or_none)
        restored = restore(gg, saved)
        time.sleep(3)
        leftovers = leftovers_of_made_up_devices(broker.retained("homeassistant/#", 5), mac)
        if leftovers:
            broker.clear_leftovers(leftovers, mac)
            restored.append("%d retained topics of made-up devices cleared on the broker" % len(leftovers))
    except Exception as e:  # noqa: BLE001 - the run must end with a clear message, whatever went wrong
        RUN_INFO["RESTORE FAILED"] = "%s: %s - restore Dev-GG by hand from %s" % (type(e).__name__, e, path)
    else:
        if restored:
            RUN_INFO["RESTORED"] = "Dev-GG was not left as found: " + "; ".join(restored)


@pytest.fixture(scope="session")
def admin_credentials(bench_env):
    """(user, password) of the administrator."""
    return bench_env.first("DEV_GG_USER", "GG_USER"), bench_env.first("DEV_GG_PASSWORD", "GG_PASSWORD")


@pytest.fixture(scope="session")
def guest_credentials():
    """(user, password) of the non-admin factory user, taken from factory_settings.ini."""
    ini = open(os.path.join(REPO_ROOT, "factory_settings.ini"), encoding="utf-8").read()

    def factory(key):
        return re.search(key + r'=\\?"([^"\\]*)', ini).group(1)

    return factory("FACTORY_GUEST_USERNAME"), factory("FACTORY_GUEST_PASSWORD")


@pytest.fixture(scope="session")
def guest_gg(dev_gg, guest_credentials):
    """Dev-GG, signed in as the non-admin factory user."""
    return Gateway(dev_gg.base, *guest_credentials)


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


# -- radio tests need a Prod-GG that does not listen ------------------------------------------------


@pytest.fixture(scope="session")
def simulator(bench_env, _radio_gate, pytestconfig):
    """The radio simulator, its blocks noted before the first frame and given back after the last.
    The radio gate is checked here, not only per test: a module fixture that sends frames is set up before
    the check of its first test, and its teardown runs even if that test was skipped."""
    allowed, reason = _radio_gate
    if not allowed:
        if release_run(pytestconfig):
            pytest.fail("Radio tests cannot run: " + reason, pytrace=False)
        pytest.skip("Radio tests cannot run: " + reason)
    if not bench_env.get("SIM_URL"):
        pytest.skip("no simulator on the bench (SIM_URL)")
    sim = Simulator(bench_env.url("SIM_URL"))
    sim.remember()
    yield sim
    sim.restore()


@pytest.fixture(scope="session")
def register_lines(dev_gg, simulator):
    """register_lines(lines): store the alarm lines on Dev-GG and adopt the made-up ones among them that are not
    registered - the simulator sends the start of a line test for each. A test that needs an alarm line of the
    gateway (actions, Home Assistant, the list of the page) gets it this way; it is a radio test then."""
    return lambda lines, **kw: adoption.register(dev_gg, simulator, lines, **kw)


@pytest.fixture(scope="session")
def _prod_radio(bench_env):
    """Prod-GG's radio switch, if the bench file names Prod-GG's address and an administrator. It is only
    used when a radio test runs while Prod-GG is on, and switched on again after the last test."""
    if not (bench_env.get("PROD_GG_URL") and bench_env.get("PROD_GG_USER")):
        yield None
        return
    radio = ProdRadio(lambda: Gateway(bench_env.url("PROD_GG_URL"), bench_env.first("PROD_GG_USER"),
                                      bench_env.first("PROD_GG_PASSWORD")), bench_env.get("PROD_GG_MAC"))
    yield radio
    problem = radio.switch_on()
    if problem:
        RUN_INFO["PROD-GG RADIO"] = problem


@pytest.fixture(scope="session")
def _radio_gate(bench_env, broker, _prod_radio):
    allowed, reason = radio_tests_allowed(broker, bench_env.get("PROD_GG_MAC"), _prod_radio)
    RUN_INFO["radio tests"] = "allowed - " + reason if allowed else "NOT RUN - " + reason
    return allowed, reason


@pytest.fixture(autouse=True)
def _enforce_radio_gate(request):
    if request.node.get_closest_marker("rf") is None:
        return
    allowed, reason = request.getfixturevalue("_radio_gate")
    if allowed:
        radio = request.getfixturevalue("_prod_radio")
        if radio is not None:
            allowed, reason = radio.still_off()
    if allowed:
        return
    if release_run(request.config):
        pytest.fail("Radio tests cannot run: " + reason, pytrace=False)
    pytest.skip("Radio tests cannot run: " + reason)
