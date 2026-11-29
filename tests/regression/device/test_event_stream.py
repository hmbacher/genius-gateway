"""The event stream (/ws/events): only a signed-in user gets events, a subscription delivers them and an
unsubscription stops them.

The `rssi` event comes about once a second, without anything having to happen on the gateway - nothing is
changed here.
"""
import time

import pytest

from bench.events import EventStream

pytestmark = pytest.mark.device

RSSI_EVERY_S = 1.0


def _no_events_from(stream, seconds):
    stream.subscribe("rssi")
    time.sleep(seconds)
    return not stream.events


def _connect_or_none(gateway, token):
    try:
        return EventStream(gateway, token=token)
    except ConnectionError:
        return None


@pytest.mark.parametrize("token", ["", "manipulated"], ids=["without token", "manipulated token"])
def test_event_stream_without_valid_login_delivers_nothing(dev_gg, token):
    if token == "manipulated":
        real = dev_gg.session.headers["Authorization"].split(" ", 1)[1]
        head, payload, signature = real.split(".")
        token = ".".join((head, payload, signature[:-2] + ("AA" if signature[-2:] != "AA" else "BB")))
    stream = _connect_or_none(dev_gg, token)
    if stream is None:
        return  # refused right away
    try:
        assert _no_events_from(stream, 4 * RSSI_EVERY_S), "events without a valid login"
    finally:
        stream.close()


def test_subscription_delivers_events(dev_gg):
    with EventStream(dev_gg, "rssi") as stream:
        event = stream.wait("rssi", timeout=5 * RSSI_EVERY_S)
        assert event is not None, "no rssi event after subscribing"
        assert isinstance(event.data["rssi"], int) and event.data["rssi"] < 0


def test_non_admin_user_may_subscribe(guest_gg):
    with EventStream(guest_gg, "rssi") as stream:
        assert stream.wait("rssi", timeout=5 * RSSI_EVERY_S) is not None


def test_unsubscription_stops_the_events(dev_gg):
    with EventStream(dev_gg, "rssi", "analytics") as stream:
        assert stream.wait("rssi", timeout=5 * RSSI_EVERY_S) is not None
        stream.unsubscribe("rssi")
        time.sleep(RSSI_EVERY_S)  # one may already be on its way
        after = time.time()
        time.sleep(4 * RSSI_EVERY_S)
        assert not stream.since(after, "rssi"), "rssi events after the unsubscription"
        assert stream.since(after, "analytics"), "the other subscription stopped as well"
        assert stream.connected


def test_unknown_event_is_ignored(dev_gg):
    with EventStream(dev_gg, "no-such-event") as stream:
        time.sleep(2)
        assert stream.connected
        assert not stream.events
        stream.subscribe("rssi")
        assert stream.wait("rssi", timeout=5 * RSSI_EVERY_S) is not None


def test_two_connections_get_the_same_events(dev_gg, guest_gg):
    with EventStream(dev_gg, "rssi") as first, EventStream(guest_gg, "rssi") as second:
        assert first.wait("rssi", timeout=5 * RSSI_EVERY_S) is not None
        assert second.wait("rssi", timeout=5 * RSSI_EVERY_S) is not None
