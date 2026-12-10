"""Clients of the WebSocket logger (/ws/logger), as a logging tool connects.

The packet stream is only for clients that identify themselves: with the access token of a signed-in user
or with the logger token of the gateway.
"""
import websocket

from .env import Secret

TOKEN = "/rest/wslogger/token"


def connect_logger(gateway, query="", token=None, as_header=False, **kw):
    """Open a logger client. `query` as in "?client=name". `token`: None - the access token of the gateway
    session, "" - none at all, else the token to connect with. `as_header` sends it as an Authorization
    header instead of ?access_token=."""
    # A Secret: a failing test prints this argument - the token of a session never expires
    token = Secret(gateway.session.headers["Authorization"].split(" ", 1)[1] if token is None else token)
    url = gateway.ws_base + "/ws/logger" + query
    header = list(kw.pop("header", []))
    if token and as_header:
        header.append("Authorization: Bearer " + token)
    elif token:
        url += ("&" if "?" in url else "?") + "access_token=" + token
    kw.setdefault("timeout", 5)
    try:
        return websocket.create_connection(url, header=header, **kw)
    except Exception as e:  # noqa: BLE001 - URL and header hold the token: never let it reach a report
        raise ConnectionError("logger refused the connection: %s" % type(e).__name__) from None


def is_usable(ws, wait=3):
    """Whether an opened logger connection is one the gateway serves. The web server answers the WebSocket
    handshake before the logger can refuse a client: a refused connection opens, gets nothing and is closed."""
    try:
        ws.settimeout(wait)
        first = ws.recv()
        return bool(ws.connected and first)
    except Exception:  # noqa: BLE001 - closed or reset is the refusal
        return False
