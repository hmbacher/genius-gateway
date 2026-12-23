"""WebSocket logger: the list of connected clients (GET /rest/wslogger/clients).

Connects real WebSocket clients to /ws/logger. No radio transmission - the packet counters need received
packets and are covered by the radio tests.
"""
import time

import pytest

from bench.logger import TOKEN, connect_logger, handshake_status, is_refused

pytestmark = pytest.mark.device

CLIENTS = "/rest/wslogger/clients"
SETTINGS = "/rest/wslogger"


@pytest.fixture
def logger_enabled(dev_gg):
    """The logger switched on for the test; its setting is restored afterwards."""
    was_enabled = dev_gg.get(SETTINGS).get("wsLoggerEnabled")
    if not was_enabled:
        dev_gg.post(SETTINGS, {"wsLoggerEnabled": True})
    yield
    dev_gg.post(SETTINGS, {"wsLoggerEnabled": bool(was_enabled)})


@pytest.fixture
def connect(dev_gg):
    """Open a logger client: connect(query, ua) -> (socket, local port, first message). Closed afterwards.
    It connects as the administrator of the test session, unless another gateway session or token is given."""
    opened = []

    def _connect(query="", ua=None, gateway=None, **kw):
        ws = connect_logger(gateway or dev_gg, query, header=["User-Agent: " + ua] if ua else [], **kw)
        opened.append(ws)
        first = ws.recv()
        return ws, ws.sock.getsockname()[1], first

    yield _connect
    for ws in opened:
        try:
            ws.close()
        except Exception:  # noqa: BLE001 - already closed by the test or by the gateway
            pass


def entry(dev_gg, port):
    return next((c for c in dev_gg.get(CLIENTS)["clients"] if c["port"] == port), None)


def test_list_answers_while_enabled(dev_gg, logger_enabled):
    clients = dev_gg.get(CLIENTS)
    assert clients["enabled"] is True
    assert isinstance(clients["clients"], list)


def test_new_client_is_listed_with_its_data(dev_gg, logger_enabled, connect):
    ws, port, first = connect("?client=regression-a", ua="RegressionTest/1.0 (probe a)")
    assert '"type":"id"' in first.replace(" ", ""), "the client id is sent first"
    time.sleep(0.5)

    e = entry(dev_gg, port)
    assert e is not None, "new client listed with its port"
    assert e["address"] == ws.sock.getsockname()[0]
    assert e["name"] == "regression-a"
    assert e["userAgent"] == "RegressionTest/1.0 (probe a)"
    assert 0 <= e["connectedMs"] < 3000
    assert e["packets"] == 0 and e["bytes"] == 0


def test_name_is_decoded_cleaned_and_shortened(dev_gg, logger_enabled, connect):
    _, port, _ = connect("?client=my%20tool%2Fx%00%7F%C3%A4" + "z" * 40)
    time.sleep(0.5)

    name = entry(dev_gg, port)["name"]
    assert name.startswith("my tool/x"), "decoded, control and non-ASCII bytes dropped"
    assert len(name) <= 32


def test_client_without_name_and_user_agent(dev_gg, logger_enabled, connect):
    _, port, _ = connect()
    time.sleep(0.5)

    e = entry(dev_gg, port)
    assert e is not None
    assert "name" not in e
    assert "userAgent" not in e


def test_connected_time_grows(dev_gg, logger_enabled, connect):
    _, port, _ = connect("?client=regression-age")
    time.sleep(0.5)
    before = entry(dev_gg, port)["connectedMs"]
    time.sleep(5)
    grown = entry(dev_gg, port)["connectedMs"] - before
    assert 4500 <= grown <= 6500


def test_closed_client_leaves_the_list(dev_gg, logger_enabled, connect):
    gone, port_gone, _ = connect("?client=regression-gone")
    _, port_stays, _ = connect("?client=regression-stays")
    time.sleep(0.5)
    gone.close()
    time.sleep(1.0)

    assert entry(dev_gg, port_gone) is None
    assert entry(dev_gg, port_stays) is not None


def test_list_is_for_administrators_only(anonymous_gg, guest_gg, logger_enabled):
    assert anonymous_gg.request("GET", CLIENTS).status_code in (401, 403)
    assert guest_gg.request("GET", CLIENTS).status_code in (401, 403)


def test_switching_off_disconnects_and_refuses_clients(dev_gg, logger_enabled, connect):
    ws, port, _ = connect("?client=regression-off")
    dev_gg.post(SETTINGS, {"wsLoggerEnabled": False})
    time.sleep(1.5)

    try:
        ws.settimeout(2)
        ws.recv()
        disconnected = not ws.connected
    except Exception:  # noqa: BLE001 - closed or reset is what is expected
        disconnected = True
    assert disconnected, "switching off disconnects the clients"

    off = dev_gg.get(CLIENTS)
    assert off["enabled"] is False
    assert not any(c["port"] == port for c in off["clients"])

    # A refused client gets no connection and is never listed
    assert is_refused(dev_gg, "?client=regression-while-off")
    assert not any(c.get("name") == "regression-while-off" for c in dev_gg.get(CLIENTS)["clients"])


# -- who gets the packet stream ---------------------------------------------------------------------------

def listed(dev_gg, name):
    return next((c for c in dev_gg.get(CLIENTS)["clients"] if c.get("name") == name), None)


@pytest.fixture
def logger_token(dev_gg):
    """A fresh logger token for the test. Afterwards there is one again or none, as before - the token a
    gateway had cannot be put back: the gateway makes them up itself."""
    was_set = bool(dev_gg.get(SETTINGS).get("accessTokenSet"))
    yield dev_gg.post(TOKEN)["token"]
    if was_set:
        dev_gg.post(TOKEN)
    else:
        dev_gg.request("DELETE", TOKEN).raise_for_status()


@pytest.mark.parametrize("token", ["", "not-a-token", "0" * 32], ids=["none", "nonsense", "wrong logger token"])
def test_client_without_a_valid_token_is_refused(dev_gg, logger_enabled, logger_token, token):
    name = "regression-refused"
    assert is_refused(dev_gg, "?client=" + name, token=token)
    assert listed(dev_gg, name) is None


def test_refused_client_gets_an_http_error(dev_gg, logger_enabled):
    """The handshake of a refused client is answered with an error, not with a connection that opens and is
    closed again - a tool sees why it does not get in."""
    assert handshake_status(dev_gg, "?client=regression-status") == 101
    assert handshake_status(dev_gg, "?client=regression-status", token="not-a-token") == 403
    assert handshake_status(dev_gg, "?client=regression-status", token="") == 403


def test_every_signed_in_user_is_admitted(dev_gg, guest_gg, logger_enabled, connect):
    """The Packet Visualizer is for every user: the logger takes the access token of a guest as well."""
    connect("?client=regression-admin")
    connect("?client=regression-guest", gateway=guest_gg)
    time.sleep(0.5)

    assert listed(dev_gg, "regression-admin")["user"] == dev_gg.username
    assert listed(dev_gg, "regression-guest")["user"] == guest_gg.username
    assert "loggerToken" not in listed(dev_gg, "regression-guest")


@pytest.mark.parametrize("as_header", [False, True], ids=["in the URL", "as a header"])
def test_logger_token_admits_a_tool(dev_gg, logger_enabled, logger_token, connect, as_header):
    assert len(logger_token) == 32
    _, _, first = connect("?client=regression-tool", token=logger_token, as_header=as_header)
    assert '"type":"id"' in first.replace(" ", "")
    time.sleep(0.5)

    e = listed(dev_gg, "regression-tool")
    assert e["loggerToken"] is True
    assert "user" not in e


def test_logger_token_is_shown_to_administrators_only(dev_gg, guest_gg, anonymous_gg, logger_token):
    assert dev_gg.get(TOKEN)["token"] == logger_token

    # Every signed-in user reads the settings: they say that there is a token, not which
    settings = guest_gg.request("GET", SETTINGS)
    assert settings.json().get("accessTokenSet") is True
    assert logger_token not in settings.text
    assert logger_token not in dev_gg.request("GET", SETTINGS).text

    for other in (guest_gg, anonymous_gg):
        for method in ("GET", "POST", "DELETE"):
            assert other.request(method, TOKEN).status_code in (401, 403), method
    assert dev_gg.get(TOKEN)["token"] == logger_token, "untouched by the refused requests"


def test_replaced_token_disconnects_its_clients(dev_gg, logger_enabled, logger_token, connect):
    tool, _, _ = connect("?client=regression-old-token", token=logger_token)
    user, _, _ = connect("?client=regression-user")
    time.sleep(0.5)

    replaced = dev_gg.post(TOKEN)["token"]
    assert replaced != logger_token and len(replaced) == 32
    time.sleep(1.5)

    assert listed(dev_gg, "regression-old-token") is None, "the tool with the old token is disconnected"
    assert listed(dev_gg, "regression-user") is not None, "a signed-in user stays"
    assert is_refused(dev_gg, "?client=regression-old-token", token=logger_token)
    connect("?client=regression-new-token", token=replaced)


def test_revoked_token_admits_nobody(dev_gg, logger_enabled, logger_token, connect):
    connect("?client=regression-revoked", token=logger_token)
    time.sleep(0.5)

    assert dev_gg.request("DELETE", TOKEN).json()["token"] == ""
    time.sleep(1.5)

    assert dev_gg.get(SETTINGS)["accessTokenSet"] is False
    assert dev_gg.get(TOKEN)["token"] == ""
    assert listed(dev_gg, "regression-revoked") is None
    assert is_refused(dev_gg, "?client=regression-late", token=logger_token)
    # No token at all is not "the empty token"
    assert is_refused(dev_gg, "?client=regression-empty", token="")


@pytest.mark.slow
def test_logger_token_survives_a_restart(dev_gg, logger_enabled, logger_token, connect):
    dev_gg.restart()

    assert dev_gg.get(TOKEN)["token"] == logger_token
    connect("?client=regression-after-restart", token=logger_token)
