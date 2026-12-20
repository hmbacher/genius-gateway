"""Who may read what over REST: nobody without a login, the non-admin user the status pages,
the administrator everything.

Only GET requests - nothing is changed. Settings that hold a password (MQTT, WiFi, access point, users)
are requested without a login and as the non-admin user only: the suite never reads them.
"""
import pytest

pytestmark = pytest.mark.device

# Answer without a login
PUBLIC = ["/rest/features", "/rest/health"]

# Any signed-in user
SIGNED_IN = [
    "/rest/alarm-lines", "/rest/alarm-publishing", "/rest/apStatus", "/rest/cc1101/pin-profile",
    "/rest/cc1101/state", "/rest/cc1101/status", "/rest/config-check-probe/discovered",
    "/rest/gateway-devices", "/rest/gateway-devices/runtime", "/rest/github-release", "/rest/log",
    "/rest/log/file", "/rest/migrations",
    "/rest/mqttStatus", "/rest/ntpStatus", "/rest/report-settings", "/rest/systemStatus",
    "/rest/verifyAuthorization", "/rest/wifiStatus", "/rest/wslogger",
]

# Administrators only
ADMIN = [
    "/rest/alarm-lines/adopt", "/rest/cc1101-pins", "/rest/cc1101/statistics", "/rest/cc1101/valid-pins", "/rest/gateway-devices/unreadable",
    "/rest/gateway-settings",
    "/rest/haSettings",
    "/rest/listNetworks", "/rest/log/status", "/rest/logSettings", "/rest/ntpSettings", "/rest/packet-visualizer",
    "/rest/radio-survey", "/rest/wslogger/clients",
]

# Administrators only, and never read by the suite as administrator: they hold passwords or memory contents
# (core dump) - or, for the network scan, reading starts a WiFi scan. A token is generated in
# test_write_rights.py, for the non-admin user only. The logger token is read where it is tested
# (test_wslogger_clients.py).
ADMIN_SECRET = ["/rest/apSettings", "/rest/coreDump", "/rest/generateToken", "/rest/mqttSettings",
                "/rest/scanNetworks", "/rest/securitySettings", "/rest/wifiSettings", "/rest/wslogger/token"]

REFUSED = (401, 403)


@pytest.mark.parametrize("path", PUBLIC)
def test_public_endpoint_answers_without_login(anonymous_gg, path):
    assert anonymous_gg.request("GET", path).status_code == 200


@pytest.mark.parametrize("path", SIGNED_IN + ADMIN + ADMIN_SECRET)
def test_anonymous_request_is_refused(anonymous_gg, path):
    assert anonymous_gg.request("GET", path).status_code in REFUSED


@pytest.mark.parametrize("path", SIGNED_IN)
def test_signed_in_user_may_read(guest_gg, dev_gg, path):
    assert guest_gg.request("GET", path).status_code == 200
    assert dev_gg.request("GET", path).status_code == 200


@pytest.mark.parametrize("path", ADMIN + ADMIN_SECRET)
def test_non_admin_user_is_refused(guest_gg, path):
    assert guest_gg.request("GET", path).status_code in REFUSED


@pytest.mark.parametrize("path", ADMIN)
def test_administrator_may_read(dev_gg, path):
    # the network list answers 202 while there is no scan result
    assert dev_gg.request("GET", path).status_code in ((200, 202) if path == "/rest/listNetworks" else (200,))


def test_non_admin_user_cannot_change_smoke_detectors(guest_gg):
    """Every write is sent with data that changes nothing, in case it is wrongly accepted."""
    listing = guest_gg.get("/rest/gateway-devices")
    devices = listing["devices"]
    assert guest_gg.request("POST", "/rest/gateway-devices", json=listing).status_code in REFUSED
    assert guest_gg.request("POST", "/rest/gateway-devices/reorder",
                            json={"order": [d["id"] for d in devices]}).status_code in REFUSED
    if devices:
        assert guest_gg.request("PUT", "/rest/gateway-devices/device", json=devices[0]).status_code in REFUSED


def test_non_admin_user_cannot_change_alarm_lines(guest_gg):
    lines = guest_gg.get("/rest/alarm-lines")
    assert guest_gg.request("POST", "/rest/alarm-lines", json=lines).status_code in REFUSED
