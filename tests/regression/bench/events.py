"""The event stream of the gateway (/ws/events), as the web interface uses it.

The firmware is built without EVENT_USE_JSON: messages are msgpack in binary frames, and a subscription names
the event directly - {"event": "subscribe", "data": "alarm"}.

A subscription is in place only once the gateway has read it. A request sent right after it can be handled
first - the web server takes its connections in turn, not the messages in the order they were sent - and
the event that request causes is then not sent to this client (seen on 2026-12-23: the first event of an
adoption was missing in 54 of 300 tries, in none of 300 with the wait below). So a stream sends a ping after
its subscriptions and waits for the answer: the gateway reads the messages of one connection in their order.
"""
import os
import threading
import time

import msgpack
import websocket

from .env import Secret


class Event:
    __slots__ = ("time", "name", "data")

    def __init__(self, name, data):
        self.time, self.name, self.data = time.time(), name, data

    def __repr__(self):
        return "Event(%r, %r)" % (self.name, self.data)


class EventStream:
    """A signed-in connection to /ws/events that collects every event it receives. Use as a context manager."""

    def __init__(self, gateway, *events, token=None):
        self.events = []
        self._names = list(events)
        self._pongs = []
        # A Secret: a failing test prints this argument - the token of a session never expires
        token = Secret(gateway.session.headers["Authorization"].split(" ", 1)[1] if token is None else token)
        url = gateway.ws_base + "/ws/events" + ("?access_token=" + token if token else "")
        try:
            self._ws = websocket.create_connection(url, timeout=10)
        except Exception as e:  # noqa: BLE001 - the URL holds the token: never let it reach a report
            raise ConnectionError("event stream refused the connection: %s" % type(e).__name__) from None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()
        for name in events:
            self._send({"event": "subscribe", "data": name})
        if events:
            self.settle()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _send(self, message):
        self._ws.send(msgpack.packb(message), opcode=websocket.ABNF.OPCODE_BINARY)

    def subscribe(self, name):
        self._send({"event": "subscribe", "data": name})
        self.settle()

    def unsubscribe(self, name):
        self._send({"event": "unsubscribe", "data": name})
        self.settle()

    def settle(self, timeout=5):
        """Wait until the gateway has read everything sent so far. False if it did not answer - the
        connection may be gone, which is for the test to find out, not for this helper to report."""
        mark = os.urandom(4)
        try:
            self._ws.ping(mark)
        except Exception:  # noqa: BLE001 - closed
            return False
        end = time.time() + timeout
        while mark not in self._pongs:
            if time.time() >= end or not self._thread.is_alive():
                return False
            time.sleep(0.005)
        return True

    def _read(self):
        self._ws.settimeout(1)
        while not self._stop.is_set():
            try:
                opcode, frame = self._ws.recv_data_frame(control_frame=True)
            except websocket.WebSocketTimeoutException:
                continue
            except Exception:  # noqa: BLE001 - closed
                return
            payload = frame.data
            if opcode == websocket.ABNF.OPCODE_PONG:
                self._pongs.append(payload)
            elif opcode == websocket.ABNF.OPCODE_BINARY:
                try:
                    message = msgpack.unpackb(payload, raw=False)
                except Exception:  # noqa: BLE001 - not an event
                    continue
                if isinstance(message, dict) and "event" in message:
                    self.events.append(Event(message["event"], message.get("data")))

    @property
    def connected(self):
        return self._ws.connected and self._thread.is_alive()

    def since(self, t=0.0, name=None):
        return [e for e in self.events if e.time >= t and (name is None or e.name == name)]

    def wait(self, name, condition=None, since=0.0, timeout=15):
        """The first event `name` after `since` whose data meets `condition`, or None."""
        end = time.time() + timeout
        while True:
            for event in self.since(since, name):
                if condition is None or condition(event.data):
                    return event
            if time.time() >= end:
                return None
            time.sleep(0.1)

    def close(self):
        self._stop.set()
        try:
            self._ws.close()
        except Exception:  # noqa: BLE001
            pass
