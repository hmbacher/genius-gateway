"""WebSocket logger: the list of connected clients (GET /rest/wslogger/clients).

Connects real WebSocket clients to /ws/logger. No radio transmission - the packet counters need received
packets and are covered by the radio tests.
"""
import time

import pytest
import websocket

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
    """Open a logger client: connect(query, ua) -> (socket, local port, first message). Closed afterwards."""
    opened = []

    def _connect(query="", ua=None):
        ws = websocket.create_connection(dev_gg.ws_base + "/ws/logger" + query,
                                         header=["User-Agent: " + ua] if ua else [], timeout=5)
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

    # The web server answers the WebSocket handshake before the logger can refuse it:
    # a refused connection opens, but is unusable and never listed.
    try:
        late, _, _ = connect("?client=regression-while-off")
        late.settimeout(3)
        late.recv()
        usable = late.connected
    except Exception:  # noqa: BLE001
        usable = False
    assert not usable
    assert not any(c.get("name") == "regression-while-off" for c in dev_gg.get(CLIENTS)["clients"])
