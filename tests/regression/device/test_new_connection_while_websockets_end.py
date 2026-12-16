"""A new connection must not pay for WebSockets that end at the same moment.

When a WebSocket ends, the web server marks its connection and asks itself to close it - not the connection,
but the place it has in the server's table. It asks again every time it comes across the marked connection,
until the first request is worked off. A later request then finds the place taken by a connection that was
accepted in the meantime and closes that one: a new client is thrown out before it got an answer.

Seen as a page that stayed empty for a second visitor while the first one reloaded the packet visualizer -
the browser did not get the program of the web interface (ERR_CONNECTION_RESET) - and as event stream
connections that were closed at their handshake (test_event_stream_reconnect.py). Without the fix
(PsychicClient.cpp, httpd_sess_trigger_close) 4, 9 and 25 of 120 new connections got no answer while 1, 2
and 4 WebSockets ended the way a browser leaves a page.

Each round opens the WebSockets, ends them all at once and asks for /rest/features over new connections at
the same moment. A round without WebSockets is the control. Nothing on the gateway is changed.
"""
import socket
import struct
import threading
import time

import pytest
import websocket

pytestmark = [pytest.mark.device, pytest.mark.slow]

ROUNDS = 20
NEW_CONNECTIONS = 6


def leave_like_a_browser(ws):
    """The close frame, and the connection ended right after it - what a page does that is left."""
    ws.send_close()
    ws.sock.close()


def break_off(ws):
    """The connection ended with a reset, without a goodbye: a client that crashes or loses its network."""
    ws.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
    ws.sock.close()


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


def test_web_server_still_answers(dev_gg):
    assert dev_gg.request("GET", "/rest/features").status_code == 200
