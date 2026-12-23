"""A client that ends its side of a WebSocket first and keeps listening must not stop the web server.

A proxy between the browser and the gateway ends a WebSocket this way: it sends the close frame and the end
of its side of the connection together and goes on reading. The gateway answers the close frame and closes
the connection at once, with that answer still unacknowledged. The web server waits at this close for the
answer to arrive (SO_LINGER). If the client acknowledges the answer and the end of the connection in two
packets, the network stack frees the connection on the second one without waking the waiting close: the one
task of the web server waits for good, no request is answered any more and only a restart helps (seen on
2026-12-11 with the pages opened through a development proxy, three times out of three).

Whether a client sends one acknowledgement or two is its own timing. The test takes the timing out: its
client acknowledges every packet at once, which gives two - without the fix (src/LingerClose.cpp) the web
server stopped at the first goodbye. Nothing on the gateway is changed.
"""
import ctypes
import socket
import sys
import time

import pytest
import requests

from bench.events import EventStream

pytestmark = [pytest.mark.device]

ROUNDS = 20
SIO_TCP_SET_ACK_FREQUENCY = 0x98000017


def acknowledge_every_packet(sock):
    """Switch the delayed acknowledgement of this connection off."""
    if sys.platform == "win32":
        ws2 = ctypes.WinDLL("ws2_32", use_last_error=True)
        ws2.WSAIoctl.argtypes = [ctypes.c_size_t, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p,
                                 ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p, ctypes.c_void_p]
        frequency, returned = ctypes.c_int(1), ctypes.c_ulong(0)
        if ws2.WSAIoctl(sock.fileno(), SIO_TCP_SET_ACK_FREQUENCY, ctypes.byref(frequency), 4, None, 0,
                        ctypes.byref(returned), None, None) != 0:
            pytest.skip("this Windows does not let a program set the acknowledgement frequency")
    elif hasattr(socket, "TCP_QUICKACK"):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)
    else:
        pytest.skip("no way to switch the delayed acknowledgement off on this system")


def say_goodbye_and_keep_listening(stream):
    """Send the close frame and the end of the sending side together, then read until the gateway ends its
    side - the client goes on acknowledging what the gateway sends."""
    stream._stop.set()
    stream._thread.join(3)
    ws = stream._ws
    sock = ws.sock
    acknowledge_every_packet(sock)
    ws.send_close()
    sock.shutdown(socket.SHUT_WR)
    sock.settimeout(3)
    try:
        while sock.recv(4096):
            pass
    except OSError:
        pass
    sock.close()


def test_web_server_answers_after_clients_that_end_their_side_first(dev_gg, record_property):
    for round_ in range(1, ROUNDS + 1):
        stream = EventStream(dev_gg, "rssi")
        time.sleep(0.2)
        say_goodbye_and_keep_listening(stream)
        try:
            answer = requests.get(dev_gg.base + "/rest/features", timeout=8).status_code
        except requests.RequestException as e:
            answer = type(e).__name__
        if answer != 200:
            record_property("round", round_)
            pytest.fail("the web server stopped answering after goodbye %d of %d (%s)" % (round_, ROUNDS, answer))
    record_property("rounds", ROUNDS)
