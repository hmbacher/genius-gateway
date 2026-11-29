"""The HTTP reference (docs/api/http-api.md) against the endpoints in the source - no hardware.

Every endpoint of the firmware is listed in the overview tables of the reference, with the login check the
code really applies; and the access tests against Dev-GG try every endpoint there is. The known gaps are
listed here: an entry that gets fixed must leave the list, so the list stays true.
"""
import importlib.util
import os

import pytest

from bench.routes import Source, reference

HERE = os.path.dirname(os.path.abspath(__file__))

# In the code, missing from the overview tables of the reference (finding)
UNDOCUMENTED = {
    ("PUT", "/rest/gateway-devices/device"), ("POST", "/rest/gateway-devices/device/delete"),
    ("POST", "/rest/gateway-devices/reorder"), ("POST", "/rest/gateway-devices/import/begin"),
    ("POST", "/rest/gateway-devices/import/chunk"), ("POST", "/rest/gateway-devices/import/commit"),
    ("POST", "/rest/gateway-devices/import/abort"), ("GET", "/rest/report-settings"),
    ("POST", "/rest/report-settings"), ("GET", "/rest/cc1101-pins"), ("POST", "/rest/cc1101-pins"),
    ("GET", "/rest/cc1101/pin-profile"), ("GET", "/rest/cc1101/valid-pins"), ("GET", "/rest/cc1101/status"),
    ("POST", "/rest/cc1101/probe"), ("POST", "/rest/config-check-probe"), ("POST", "/rest/config-check-probe/stop"),
    ("POST", "/rest/config-check-probe/cancel"), ("GET", "/rest/config-check-probe/discovered"),
}

# In the reference, not in the code
NOT_IN_CODE = {("GET", "/rest/time")}

# (method, path): (login check in the code, in the reference)
AUTH_DIFFERS = {
    # the code is too open (finding)
    ("GET", "/rest/alarm-publishing"): ("user", "admin"),
    ("POST", "/rest/alarm-publishing"): ("user", "admin"),
    ("GET", "/rest/wslogger"): ("user", "admin"),
    ("POST", "/rest/wslogger"): ("user", "admin"),
    ("GET", "/rest/coreDump"): ("user", "admin"),
    # the reference is wrong
    ("GET", "/rest/features"): ("public", "user"),
    ("GET", "/rest/wifiSettings"): ("admin", "user"),
    ("POST", "/rest/wifiSettings"): ("admin", "user"),
    ("GET", "/rest/scanNetworks"): ("admin", "user"),
    ("GET", "/rest/listNetworks"): ("admin", "user"),
}


@pytest.fixture(scope="module")
def code():
    found = Source().routes()
    assert len(found) > 50, "the source was read"
    return found


@pytest.fixture(scope="module")
def documented():
    found = reference()
    assert len(found) > 40, "the reference was read"
    return found


def _load(relative):
    spec = importlib.util.spec_from_file_location("reference_check_" + os.path.basename(relative)[:-3],
                                                  os.path.join(HERE, relative))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_endpoint_is_documented(code, documented):
    missing = set(code) - set(documented) - UNDOCUMENTED
    assert not missing, "endpoints missing from docs/api/http-api.md: %s" % sorted(missing)


def test_known_gaps_are_still_gaps(code, documented):
    documented_now = UNDOCUMENTED & set(documented)
    gone = UNDOCUMENTED - set(code)
    assert not documented_now, "documented now - remove from UNDOCUMENTED: %s" % sorted(documented_now)
    assert not gone, "no longer in the code - remove from UNDOCUMENTED: %s" % sorted(gone)


def test_reference_lists_no_endpoint_that_is_gone(code, documented):
    gone = set(documented) - set(code) - NOT_IN_CODE
    assert not gone, "in the reference, not in the code: %s" % sorted(gone)
    assert not NOT_IN_CODE & set(code), "in the code now - remove from NOT_IN_CODE"


def test_reference_states_the_login_check_of_the_code(code, documented):
    differs = {k: (code[k], documented[k]) for k in set(code) & set(documented) if code[k] != documented[k]}
    assert differs == AUTH_DIFFERS


def test_access_tests_read_every_endpoint_with_its_check(code):
    """device/test_access_rights.py tries every GET endpoint at the level the code gives it."""
    rights = _load(os.path.join("device", "test_access_rights.py"))
    tested = {p: "public" for p in rights.PUBLIC}
    tested.update({p: "user" for p in rights.SIGNED_IN})
    tested.update({p: "admin" for p in rights.ADMIN + rights.ADMIN_SECRET})
    tested.update({p: "user" for p in rights.SHOULD_BE_ADMIN})  # what the code does today
    expected = {path: auth for (method, path), auth in code.items() if method == "GET"}
    assert tested == expected


def test_write_tests_send_to_every_endpoint(code):
    """device/test_write_rights.py sends to every endpoint that changes something - or says why not."""
    writes = _load(os.path.join("device", "test_write_rights.py"))
    tested = {(m, p) for m, p in writes.ADMIN_WRITES}
    tested |= {("POST", p) for p in writes.ADMIN_ACTIONS + writes.SIGNED_IN_WRITES + writes.OWN_TESTS}
    tested |= {("POST", p) for p in writes.NOT_SENT}
    expected = {k for k in code if k[0] in ("POST", "PUT")}
    assert tested == expected
    for method, path in writes.ADMIN_WRITES:
        assert code[(method, path)] == "admin", path
    for path in writes.SIGNED_IN_WRITES:
        assert code[("POST", path)] == "user", path
