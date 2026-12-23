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


def is_refused(gateway, query="", token=None, wait=3, **kw):
    """Whether the gateway refuses this logger client. Since v1.8.0 the handshake is answered with an HTTP
    error; a firmware before that answered the handshake first, so that a refused connection opened, got
    nothing and was closed. Both count."""
    try:
        ws = connect_logger(gateway, query, token, **kw)
    except ConnectionError:
        return True
    try:
        ws.settimeout(wait)
        first = ws.recv()
        return not (ws.connected and first)
    except Exception:  # noqa: BLE001 - closed or reset is the refusal
        return True
    finally:
        try:
            ws.close()
        except Exception:  # noqa: BLE001
            pass


def handshake_status(gateway, query="", token=None):
    """The HTTP status the gateway answers the WebSocket handshake of a logger client with: 101 if it is
    admitted."""
    token = Secret(gateway.session.headers["Authorization"].split(" ", 1)[1] if token is None else token)
    url = gateway.ws_base + "/ws/logger" + query
    if token:
        url += ("&" if "?" in url else "?") + "access_token=" + token
    try:
        websocket.create_connection(url, timeout=5).close()
        return 101
    except websocket.WebSocketBadStatusException as e:
        return e.status_code
    except Exception as e:  # noqa: BLE001 - the URL holds the token: never let it reach a report
        raise ConnectionError("no answer to the handshake: %s" % type(e).__name__) from None
