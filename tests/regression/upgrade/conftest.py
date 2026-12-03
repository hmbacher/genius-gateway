"""The upgrade stage: one real upgrade of the device under test per start version, shared by all tests."""
import os

import pytest

from bench.flash import SerialFlash
from bench.replay import History
from bench.run import BACKUP_DIR, FIRMWARE_DIR, RUN_INFO
from bench.upgrade import DISCOVERY_PREFIX, UpgradeRun, release_binary, version_tuple


def pytest_collection_modifyitems(config, items):
    """An upgrade test that applies to some start versions only says so - @pytest.mark.starts(before="1.6.0")
    or (since="1.6.0") - and is left out for the others. Not skipped: a skipped test in the report of a run is
    a test that should have run."""
    left_out = []
    for item in items:
        marker = item.get_closest_marker("starts")
        start = getattr(item, "callspec", None) and item.callspec.params.get("upgrade")
        if marker is None or not start:
            continue
        before, since = marker.kwargs.get("before"), marker.kwargs.get("since")
        if (before and not version_tuple(start) < version_tuple(before)) or \
                (since and version_tuple(start) < version_tuple(since)):
            left_out.append(item)
    if left_out:
        config.hook.pytest_deselected(items=left_out)
        items[:] = [item for item in items if item not in left_out]


def pytest_generate_tests(metafunc):
    if "upgrade" in metafunc.fixturenames:
        versions = [v.strip() for v in metafunc.config.getoption("--upgrade-from").split(",") if v.strip()]
        metafunc.parametrize("upgrade", versions, indirect=True, scope="module", ids=["from %s" % v for v in versions])


@pytest.fixture(scope="module")
def upgrade(request, dev_gg, broker, bench_env, pytestconfig, serial_log):
    """The device under test, upgraded from the old release `request.param` to the firmware under test.
    The device is put back - flash and all - when the tests of the file are through."""
    candidate = pytestconfig.getoption("--firmware-bin")
    port = bench_env.first("DEV_GG_SERIAL_PORT", "GG_SERIAL_PORT")
    missing = None
    if not candidate:
        missing = "the upgrade stage needs the firmware under test: --firmware-bin=<file>"
    elif not port:
        missing = "the upgrade stage needs the serial port of Dev-GG (DEV_GG_SERIAL_PORT)"
    if missing:
        if pytestconfig.getoption("--release") or pytestconfig.getoption("--profile") == "release":
            pytest.fail(missing, pytrace=False)
        pytest.skip(missing)

    status = dev_gg.system_status()
    old_binary = release_binary(request.param, status["build_target"], FIRMWARE_DIR)
    run = UpgradeRun(dev_gg, broker, SerialFlash(port), bench_env["DEV_GG_MAC"], BACKUP_DIR)
    pause = serial_log.paused("upgrade from %s - esptool needs the port" % request.param)
    pause.__enter__()
    try:
        run.run(request.param, old_binary, status["firmware_version"], os.path.abspath(candidate))
        yield run
    finally:
        try:
            run.restore()
        except Exception as e:  # noqa: BLE001 - the run must end with a clear message, whatever went wrong
            RUN_INFO["RESTORE FAILED"] = ("%s: %s - write %s back to Dev-GG by hand (esptool write-flash 0x0)"
                                                % (type(e).__name__, e, run.backup_path))
        pause.__exit__(None, None, None)
        RUN_INFO["upgrade from %s" % request.param] = "; ".join(run.log)


@pytest.fixture
def history(upgrade, broker, ha):
    """A gateway with a made-up MAC in Home Assistant, to replay the recorded upgrade on. Removed afterwards."""
    h = History(broker, ha, upgrade.mac, DISCOVERY_PREFIX)
    yield h
    left = h.remove()
    assert left == {"entities": [], "devices": 0}, "left in Home Assistant of the made-up gateway %s: %s" % (h.mac, left)
