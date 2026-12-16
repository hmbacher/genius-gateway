"""A new connection must not pay for WebSockets that end at the same moment.

When a WebSocket ends, the web server marks its connection and asks itself to close it - not the connection,
but the place it has in the server's table. A request that is worked off after the connection is gone finds
the place taken by a connection that was accepted in the meantime and closes that one: a new client is
thrown out before it got an answer. Two ways lead there:

- The server asks again every time it comes across the marked connection, until the first request is worked
  off. Without the fix 4, 9 and 25 of 120 new connections got no answer while 1, 2 and 4 WebSockets ended
  the way a browser leaves a page.
- The client says goodbye and is gone before the server gets to answer it: the server is busy with other
  requests meanwhile, as it is when a page loads. It then asks for the close and takes the connection down
  itself right after it. Without the fix a new connection got no answer in 18 of 20 rounds.

Seen as a page that stayed empty for a second visitor while the first one reloaded the packet visualizer -
the browser did not get the program of the web interface (ERR_CONNECTION_RESET) - and as event stream
connections that were closed at their handshake (test_event_stream_reconnect.py). The fix is in
PsychicClient.cpp (httpd_sess_trigger_close).

Each round opens the WebSockets, ends them all at once and asks for /rest/features over new connections at
the same moment. A round without WebSockets is the control. Nothing on the gateway is changed.
"""
import contextlib
import socket
import struct
import threading
import time

import pytest
import requests
import websocket

pytestmark = [pytest.mark.device, pytest.mark.slow]

ROUNDS = 20
NEW_CONNECTIONS = 6
BIG_FILE = "/cytoscape/cytoscape.min.js"


def leave_like_a_browser(ws):
    """The close frame, and the connection ended right after it - what a page does that is left."""
    ws.send_close()
    ws.sock.close()


def break_off(ws):
    """The connection ended with a reset, without a goodbye: a client that crashes or loses its network."""
    ws.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
    ws.sock.close()


def say_goodbye_and_be_gone(ws):
    """The close frame, and a reset a moment later: the goodbye arrives, the answer to it cannot be sent."""
    ws.send_close()
    time.sleep(0.02)
    break_off(ws)


@contextlib.contextmanager
def busy_web_server(dev_gg):
    """Two clients fetch a large file of the web interface over and over, as a browser does that loads a
    page: the web server gets to the other connections late."""
    stop = threading.Event()

    def fetch():
        session = requests.Session()
        while not stop.is_set():
            try:
                session.get(dev_gg.base + BIG_FILE, timeout=10)
            except requests.RequestException:
                session = requests.Session()

    threads = [threading.Thread(target=fetch, daemon=True) for _ in range(2)]
    for thread in threads:
        thread.start()
    try:
        yield
    finally:
        stop.set()
        for thread in threads:
            thread.join(15)


def ask(host, answers, delay):
    """One new connection, one request. Notes "ok", or what happened instead."""
    time.sleep(delay)
    sock = socket.socket()
    sock.settimeout(8)
    try:
        sock.connect((host, 80))
        sock.sendall(b"GET /rest/features HTTP/1.1\r\nHost: " + host.encode() + b"\r\nConnection: close\r\n\r\n")
        data = sock.recv(200)
        answers.append("ok" if data.startswith(b"HTTP/1.1 200") else "closed without an answer" if not data
                       else "another answer")
    except ConnectionResetError:
        answers.append("reset")
    except OSError as e:
        answers.append(type(e).__name__)
    finally:
        sock.close()


def rounds(dev_gg, websockets, end):
    """Answers of all new connections of ROUNDS rounds, and the rounds in which one got none."""
    host = dev_gg.base.split("//", 1)[1]
    token = dev_gg.session.headers["Authorization"].split(" ", 1)[1]  # stays out of every message
    answers, bad_rounds = [], []
    for round_ in range(1, ROUNDS + 1):
        opened = []
        try:
            for _ in range(websockets):
                opened.append(websocket.create_connection(dev_gg.ws_base + "/ws/events?access_token=" + token, timeout=10))
        except Exception as e:  # noqa: BLE001 - the URL holds the token: never let it reach a report
            for ws in opened:
                break_off(ws)
            pytest.fail("a WebSocket did not open in round %d (%s)" % (round_, type(e).__name__), pytrace=False)
        time.sleep(0.4)
        got = []
        threads = [threading.Thread(target=ask, args=(host, got, 0.004 * i), daemon=True)
                   for i in range(NEW_CONNECTIONS)]
        for thread in threads:
            thread.start()
        for ws in opened:
            end(ws)
        for thread in threads:
            thread.join()
        answers += got
        if any(answer != "ok" for answer in got):
            bad_rounds.append(round_)
        time.sleep(1.0)
    return answers, bad_rounds


def lost(answers):
    count = {}
    for answer in answers:
        if answer != "ok":
            count[answer] = count.get(answer, 0) + 1
    return count


def test_control__new_connections_are_answered_while_no_websocket_ends(dev_gg):
    answers, _ = rounds(dev_gg, 0, None)
    assert lost(answers) == {} and len(answers) == ROUNDS * NEW_CONNECTIONS


@pytest.mark.parametrize("websockets", [1, 2, 4])
def test_new_connections_are_answered_while_pages_are_left(dev_gg, record_property, websockets):
    answers, bad_rounds = rounds(dev_gg, websockets, leave_like_a_browser)
    record_property("new connections", len(answers))
    record_property("without an answer", len(answers) - answers.count("ok"))
    assert lost(answers) == {}, "new connections without an answer, in rounds %s of %d" % (bad_rounds, ROUNDS)


@pytest.mark.parametrize("websockets", [2, 4])
def test_new_connections_are_answered_while_clients_break_off(dev_gg, record_property, websockets):
    answers, bad_rounds = rounds(dev_gg, websockets, break_off)
    record_property("new connections", len(answers))
    record_property("without an answer", len(answers) - answers.count("ok"))
    assert lost(answers) == {}, "new connections without an answer, in rounds %s of %d" % (bad_rounds, ROUNDS)


def test_control__new_connections_are_answered_by_a_busy_web_server(dev_gg):
    assert dev_gg.request("GET", BIG_FILE).status_code == 200, "the large file the test keeps the web server busy with"
    with busy_web_server(dev_gg):
        answers, _ = rounds(dev_gg, 0, None)
    assert lost(answers) == {} and len(answers) == ROUNDS * NEW_CONNECTIONS


@pytest.mark.parametrize("websockets", [1, 2, 4])
def test_new_connections_are_answered_while_clients_are_gone_before_their_goodbye_is_answered(dev_gg, record_property,
                                                                                              websockets):
    with busy_web_server(dev_gg):
        answers, bad_rounds = rounds(dev_gg, websockets, say_goodbye_and_be_gone)
    record_property("new connections", len(answers))
    record_property("without an answer", len(answers) - answers.count("ok"))
    assert lost(answers) == {}, "new connections without an answer, in rounds %s of %d" % (bad_rounds, ROUNDS)


def test_web_server_still_answers(dev_gg):
    assert dev_gg.request("GET", "/rest/features").status_code == 200
