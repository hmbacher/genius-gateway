"""Is the bench in the state a run needs? Changes nothing."""
import pytest

pytestmark = pytest.mark.bench


def test_dev_gg_runs_the_expected_firmware(dev_gg, pytestconfig):
    expected = pytestconfig.getoption("--expect-version")
    if not expected:
        pytest.skip("no --expect-version given")
    assert dev_gg.system_status()["firmware_version"] == expected


def test_dev_gg_is_connected_to_the_broker(dev_gg, broker):
    assert broker.gateway_status(dev_gg.mac_id) == "online"


def test_guest_can_sign_in_and_read_the_device_list(guest_gg):
    assert guest_gg.request("GET", "/rest/gateway-devices").status_code == 200


def test_anonymous_requests_are_refused(anonymous_gg):
    assert anonymous_gg.request("GET", "/rest/systemStatus").status_code in (401, 403)


def test_dev_gg_has_headroom(dev_gg):
    """A device that starts a run short of memory makes every later failure ambiguous."""
    status = dev_gg.system_status()
    free = status["free_heap"] / status["total_heap"]
    assert free > 0.25, "only %.0f %% heap free before the run" % (free * 100)
