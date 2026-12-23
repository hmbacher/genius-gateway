"""A new connection to the event stream must not pay for the end of the one before it.

When a client of the event stream breaks off, the next event the gateway sends to it fails and the gateway
asks its web server to close the connection. That request used to name the place of the connection in the
session table of the web server - and if the connection had ended there by itself in the meantime and a new
client had connected, the new client had that place and was closed right at its handshake (seen once in six
runs of test_event_stream.py on 2026-11-29, as a ConnectionResetError).

The test makes that collision likely instead of waiting for it: a client breaks off without a goodbye just
before the `rssi` event that comes every second, the next one connects at the same moment, and a few slow
requests keep the web server busy meanwhile. Nothing on the gateway is changed.
"""
import random
import socket
import struct
import threading
import time

import pytest
import requests

from bench.events import EventStream

pytestmark = [pytest.mark.device, pytest.mark.slow]

RSSI_EVERY_S = 1.0
ROUNDS = 200


def break_off(stream):
    """End the connection with a reset, as a client that crashes or loses its network does: the gateway is
    not told, its next event for the client cannot be sent."""
    stream._stop.set()
    sock = stream._ws.sock
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
    sock.close()


def test_new_connection_survives_the_end_of_the_one_before(dev_gg, record_property):
    headers = dict(dev_gg.session.headers)  # holds the token: stays out of every message below

    def keep_busy(at):
        time.sleep(max(0.0, at - time.time()))
        try:
            requests.get(dev_gg.base + "/rest/systemStatus", headers=headers, timeout=10)
        except requests.RequestException:
            pass

    dropped = []
    stream = EventStream(dev_gg, "rssi")
    try:
        last = stream.wait("rssi", timeout=5 * RSSI_EVERY_S)
        assert last is not None, "no rssi event to time the test by"
        for round_ in range(ROUNDS):
            # The next event is due a second after the last one. The client breaks off shortly before,
            # while requests that started a little earlier keep the web server from noticing at once.
            due = last.time + RSSI_EVERY_S
            lead = random.uniform(0.010, 0.120)
            busy = [threading.Thread(target=keep_busy, args=(due - lead - random.uniform(0.0, 0.060),), daemon=True)
                    for _ in range(3)]
            for thread in busy:
                thread.start()
            time.sleep(max(0.0, due - lead - time.time()))
            break_off(stream)

            # The next client, at once. It must get its connection and its events.
            started = time.time()
            try:
                stream = EventStream(dev_gg, "rssi")
                last = stream.wait("rssi", since=started, timeout=4 * RSSI_EVERY_S)
                how = "connected, no event in %d s, connection %s" % (
                    4 * RSSI_EVERY_S, "still open" if stream.connected else "ended")
            except ConnectionError as error:  # (its text names the kind of failure, nothing of the address)
                stream, last, how = None, None, str(error)
            if last is None:
                dropped.append("%d (broke off %d ms before the event; %s after %.1f s)"
                               % (round_ + 1, lead * 1000, how, time.time() - started))
                if stream is not None:
                    stream.close()
                time.sleep(2 * RSSI_EVERY_S)
                stream = EventStream(dev_gg, "rssi")
                last = stream.wait("rssi", timeout=5 * RSSI_EVERY_S)
                assert last is not None, "no event stream after a dropped connection (round %d)" % (round_ + 1)
            for thread in busy:
                thread.join()
    finally:
        if stream is not None:
            stream.close()

    record_property("rounds", ROUNDS)
    record_property("dropped", len(dropped))
    assert not dropped, "%d of %d new connections were dropped, in round %s" % (len(dropped), ROUNDS, ", ".join(dropped))
