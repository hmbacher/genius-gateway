"""Who may change what over REST, and what a login is worth: every endpoint that changes something refuses
a request without a login and from the non-admin user; a wrong password and a doctored token get nothing.

Every request is built so that it changes nothing should it be wrongly accepted: settings get a JSON array
instead of an object, which every handler answers with 400; actions get a body they refuse. Not sent from
here: the factory reset (would wipe Dev-GG), the start of a Signal Probe (would transmit), the new logger
token and clearing the radio survey (they take no body - their refusals are tested next to what they change).
"""
import base64
import json

import pytest

from bench.env import Secret

pytestmark = pytest.mark.device

REFUSED = (401, 403)
NOT_AN_OBJECT = []

# Administrators only (method, path) - sent with NOT_AN_OBJECT
ADMIN_WRITES = [
    ("POST", "/rest/gateway-devices"), ("PUT", "/rest/gateway-devices/device"),
    ("POST", "/rest/gateway-devices/device/delete"), ("POST", "/rest/gateway-devices/device/reset-status"),
    ("POST", "/rest/gateway-devices/reorder"), ("POST", "/rest/gateway-devices/import/chunk"),
    ("POST", "/rest/gateway-devices/import/commit"), ("POST", "/rest/gateway-devices/import/abort"),
    ("POST", "/rest/alarm-lines"), ("POST", "/rest/alarm-lines/do"), ("POST", "/rest/end-alarms"),
    ("POST", "/rest/gateway-settings"), ("POST", "/rest/packet-visualizer"), ("POST", "/rest/cc1101-pins"),
    ("POST", "/rest/cc1101/probe"), ("POST", "/rest/cc1101/radio"), ("POST", "/rest/haSettings"),
    ("POST", "/rest/apSettings"), ("POST", "/rest/logSettings"),
    ("POST", "/rest/mqttSettings"), ("POST", "/rest/ntpSettings"), ("POST", "/rest/securitySettings"),
    ("POST", "/rest/wifiSettings"), ("POST", "/rest/time"), ("POST", "/rest/downloadUpdate"),
    ("POST", "/rest/radio-survey/discovery"), ("POST", "/rest/radio-survey/discovery/lines"),
    ("POST", "/rest/radio-survey/discovery/end-test"), ("POST", "/rest/radio-survey/positions"),
    ("POST", "/rest/radio-survey/forget"),
    # every signed-in user may read these, up to v1.6.1 also change them
    ("POST", "/rest/alarm-publishing"), ("POST", "/rest/report-settings"), ("POST", "/rest/wslogger"),
]
# Administrators only, without a body: harmless should one be wrongly accepted (nothing runs, nothing is open)
ADMIN_ACTIONS = ["/rest/end-alarmblocking", "/rest/config-check-probe/stop", "/rest/config-check-probe/cancel",
                 "/rest/cc1101/rx", "/rest/migrations/retry", "/rest/gateway-devices/unreadable/acknowledge",
                 "/rest/radio-survey/discovery/cancel", "/rest/radio-survey/discovery/dismiss",
                 "/rest/haConflicts/acknowledge"]
# Sent on their own below
OWN_TESTS = ["/rest/gateway-devices/import/begin", "/rest/restart", "/rest/uploadFirmware"]
# Never sent: why
NOT_SENT = {
    "/rest/haConflicts/separate": "would give the smoke detectors and alarm lines of Dev-GG new devices in Home "
                                  "Assistant should it be wrongly accepted - test_ha_own_devices.py sends it "
                                  "without the rights, below the test prefix",
    "/rest/factoryReset": "would wipe Dev-GG should it be wrongly accepted",
    "/rest/config-check-probe": "would transmit a Signal Probe should it be wrongly accepted",
    "/rest/radio-survey/clear": "takes no body, so a wrongly accepted request would clear the radio survey of "
                                "Dev-GG - test_radio_survey.py sends it and compares the survey afterwards",
    "/rest/sleep": "not in the build (FT_SLEEP=0)",
    "/rest/signIn": "open to everybody - see the sign-in tests",
    "/rest/wslogger/token": "takes no body, so a wrongly accepted request would replace the logger token - "
                            "test_wslogger_clients.py sends it and compares the token afterwards",
}


def _send(gateway, method, path):
    return gateway.request(method, path, json=NOT_AN_OBJECT).status_code


# -- sign-in and token ----------------------------------------------------------------------------


def test_wrong_password_is_refused(dev_gg, admin_credentials):
    user, password = admin_credentials
    r = dev_gg.anonymous().request("POST", "/rest/signIn", json={"username": user, "password": password + "x"})
    assert r.status_code == 401
    assert "access_token" not in r.text


def test_unknown_user_is_refused(dev_gg):
    r = dev_gg.anonymous().request("POST", "/rest/signIn", json={"username": "gg-test-nobody", "password": "x"})
    assert r.status_code == 401


def test_administrator_generates_a_token_for_a_user(dev_gg, guest_credentials):
    """/rest/generateToken: a token for the non-admin user, without that user's password. It is what a
    sign-in of that user returns - it works, and it is no administrator's token."""
    r = dev_gg.request("GET", "/rest/generateToken", params={"username": guest_credentials[0]})
    assert r.status_code == 200
    token = Secret(r.json()["token"])  # a Secret: a failing assertion below must not print it
    assert _payload(token) == {"username": guest_credentials[0], "admin": False}
    as_guest = _with_token(dev_gg, token)
    assert as_guest.request("GET", "/rest/verifyAuthorization").status_code == 200
    assert as_guest.request("GET", "/rest/alarm-lines").status_code == 200, "a signed-in user's read"
    assert as_guest.request("GET", "/rest/gateway-settings").status_code in REFUSED, "no administrator's read"
    assert as_guest.request("GET", "/rest/generateToken",
                            params={"username": guest_credentials[0]}).status_code in REFUSED


def test_no_token_for_an_unknown_user(dev_gg):
    r = dev_gg.request("GET", "/rest/generateToken", params={"username": "gg-test-nobody"})
    assert r.status_code == 401
    assert "token" not in r.text


def test_token_request_without_a_user_is_refused(dev_gg):
    """Up to v1.6.2 this request crashed the gateway (the missing parameter was dereferenced)."""
    uptime = dev_gg.system_status()["uptime"]
    r = dev_gg.request("GET", "/rest/generateToken")
    assert r.status_code == 400
    assert "token" not in r.text
    assert dev_gg.system_status()["uptime"] >= uptime, "the gateway did not restart"


def _with_token(gateway, token):
    other = gateway.anonymous()
    other.session.headers["Authorization"] = "Bearer " + token
    return other


def _b64(data):
    return base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).rstrip(b"=").decode()


def _payload(token):
    part = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def test_token_with_a_changed_signature_is_refused(guest_gg):
    head, payload, signature = guest_gg.session.headers["Authorization"].split(" ", 1)[1].split(".")
    changed = signature[:-2] + ("AA" if signature[-2:] != "AA" else "BB")
    gateway = _with_token(guest_gg, ".".join((head, payload, changed)))
    assert gateway.request("GET", "/rest/verifyAuthorization").status_code == 401
    assert gateway.request("GET", "/rest/systemStatus").status_code in REFUSED


def test_guest_token_made_admin_is_refused(guest_gg):
    """The non-admin user's token with `admin` set in its payload, the signature left as it was."""
    head, payload, signature = guest_gg.session.headers["Authorization"].split(" ", 1)[1].split(".")
    claims = _payload(".".join((head, payload, signature)))
    assert claims.get("admin") is False
    gateway = _with_token(guest_gg, ".".join((head, _b64(dict(claims, admin=True)), signature)))
    assert gateway.request("GET", "/rest/verifyAuthorization").status_code == 401
    assert gateway.request("GET", "/rest/gateway-settings").status_code in REFUSED


def test_unsigned_token_is_refused(guest_gg):
    claims = _payload(guest_gg.session.headers["Authorization"].split(" ", 1)[1])
    token = ".".join((_b64({"alg": "none", "typ": "JWT"}), _b64(dict(claims, admin=True)), ""))
    gateway = _with_token(guest_gg, token)
    assert gateway.request("GET", "/rest/verifyAuthorization").status_code == 401
    assert gateway.request("GET", "/rest/gateway-settings").status_code in REFUSED


def _status_with_query_token(gateway, token):
    return gateway.request("GET", "/rest/systemStatus?access_token=" + token).status_code


def test_token_in_the_query_is_checked_too(guest_gg):
    """The web interface signs its WebSocket connections in with ?access_token=. The tokens are Secrets: a
    failing assertion shows the arguments of the call."""
    token = Secret(guest_gg.session.headers["Authorization"].split(" ", 1)[1])
    anonymous = guest_gg.anonymous()
    assert _status_with_query_token(anonymous, token) == 200
    assert _status_with_query_token(anonymous, Secret(token[:-2] + "AA")) in REFUSED


# -- writing endpoints ----------------------------------------------------------------------------


@pytest.mark.parametrize("method, path", ADMIN_WRITES, ids=[p for _, p in ADMIN_WRITES])
def test_write_without_login_is_refused(anonymous_gg, method, path):
    assert _send(anonymous_gg, method, path) in REFUSED


@pytest.mark.parametrize("method, path", ADMIN_WRITES, ids=[p for _, p in ADMIN_WRITES])
def test_write_as_non_admin_user_is_refused(guest_gg, method, path):
    assert _send(guest_gg, method, path) in REFUSED


@pytest.mark.parametrize("method, path", ADMIN_WRITES, ids=[p for _, p in ADMIN_WRITES])
def test_administrator_passes_the_check(dev_gg, method, path):
    """The administrator gets past the login check and is stopped by the body - so the refusals above come
    from the check, not from the body."""
    assert _send(dev_gg, method, path) not in REFUSED


@pytest.mark.parametrize("path", ADMIN_ACTIONS)
def test_action_without_login_is_refused(anonymous_gg, path):
    assert anonymous_gg.request("POST", path).status_code in REFUSED


@pytest.mark.parametrize("path", ADMIN_ACTIONS)
def test_action_as_non_admin_user_is_refused(guest_gg, path):
    assert guest_gg.request("POST", path).status_code in REFUSED


def test_import_session_is_refused(anonymous_gg, guest_gg, dev_gg):
    """Opening an import session; one that was wrongly opened is closed again."""
    for gateway in (anonymous_gg, guest_gg):
        r = gateway.request("POST", "/rest/gateway-devices/import/begin")
        if r.status_code == 200:
            dev_gg.post("/rest/gateway-devices/import/abort", {"sessionId": r.json()["sessionId"]})
        assert r.status_code in REFUSED


def test_restart_is_refused(anonymous_gg, guest_gg, dev_gg):
    before = dev_gg.system_status()["uptime"]
    assert anonymous_gg.request("POST", "/rest/restart").status_code in REFUSED
    assert guest_gg.request("POST", "/rest/restart").status_code in REFUSED
    assert dev_gg.system_status()["uptime"] >= before, "no restart"


def test_firmware_upload_is_refused(anonymous_gg, guest_gg):
    """An MD5 file of the wrong length: refused by the login check, else by its length (422)."""
    for gateway in (anonymous_gg, guest_gg):
        r = gateway.request("POST", "/rest/uploadFirmware", files={"file": ("gg-test.md5", b"0123")})
        assert r.status_code in REFUSED
