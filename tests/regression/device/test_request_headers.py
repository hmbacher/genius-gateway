"""Requests with many header bytes are answered.

A browser that reaches the gateway through a reverse proxy sends more than its own headers with every request:
the cookies of every service of that domain, and what the proxy adds. Up to v1.7.0 the gateway took 2 KB of
header fields per request and answered anything above with "Header fields are too long" - the page did not
load, for a reason that had nothing to do with the gateway. It takes 8 KB now. Above that it still refuses,
and goes on answering.

Nothing is changed on Dev-GG: every request here is a read.
"""
import pytest
import requests
import websocket

from bench.env import Secret

pytestmark = pytest.mark.device

STATUS = "/rest/systemStatus"
LIMIT = 8192
TOO_LONG = 431


def cookies(size):
    """A Cookie header of `size` bytes, as several services of one domain leave it behind."""
    parts, n = [], 0
    while len("; ".join(parts)) < size:
        parts.append("gg-test-service-%d=%s" % (n, "x" * 380))
        n += 1
    return "; ".join(parts)[:size]


@pytest.mark.parametrize("size", [1500, 3000, 6000, 7600])
def test_request_with_many_header_bytes_is_answered(dev_gg, anonymous_gg, size):
    """The page itself (no login) and a REST request that carries the login among the other headers."""
    page = requests.get(anonymous_gg.base + "/", headers={"Cookie": cookies(size)}, timeout=20)
    assert page.status_code == 200, "the page did not come with %d bytes of cookies: %d" % (size, page.status_code)
    assert "text/html" in page.headers["Content-Type"]
    answer = dev_gg.request("GET", STATUS, headers={"Cookie": cookies(size)})
    assert answer.status_code == 200, "a signed-in request with %d bytes of cookies got %d" % (size, answer.status_code)
    assert answer.json()["firmware_version"] == dev_gg.system_status()["firmware_version"]


def test_event_stream_connects_with_many_header_bytes(dev_gg):
    """The WebSocket of the web interface is opened by the same browser, with the same cookies."""
    token = Secret(dev_gg.session.headers["Authorization"].split(" ", 1)[1])
    try:
        ws = websocket.create_connection(dev_gg.ws_base + "/ws/events?access_token=" + token, timeout=10,
                                         header=["Cookie: " + cookies(6000)])
    except Exception as e:  # noqa: BLE001 - the URL holds the token: never let it reach a report
        raise AssertionError("the event stream refused a connection with 6000 bytes of cookies: %s"
                             % type(e).__name__) from None
    try:
        assert ws.connected and ws.getstatus() == 101
    finally:
        ws.close()


def test_request_above_the_limit_is_refused_and_the_gateway_goes_on(dev_gg, anonymous_gg):
    before = dev_gg.system_status()
    for _ in range(10):
        try:
            refused = requests.get(anonymous_gg.base + "/", headers={"Cookie": cookies(LIMIT + 800)}, timeout=20)
        except (requests.ConnectionError, requests.exceptions.ChunkedEncodingError):
            continue  # the gateway may end the connection before the client has sent or read all of it
        assert refused.status_code == TOO_LONG, refused.status_code
        assert "too long" in refused.text
    after = dev_gg.system_status()
    assert after["uptime"] >= before["uptime"], "the gateway restarted"
    assert dev_gg.request("GET", STATUS, headers={"Cookie": cookies(6000)}).status_code == 200
