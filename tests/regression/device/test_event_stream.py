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


@pytest.mark.parametrize("who", ["guest_gg", "dev_gg"], ids=["non-admin user", "administrator"])
def test_gateway_settings_cannot_be_changed_over_the_event_stream(request, dev_gg, who):
    """The event only reports the settings, and only to administrators; changing them is for administrators
    over REST. Up to v1.6.1 any signed-in client changed them by sending the event. A harmless switch is
    tried, and put back if it moved."""
    found = dev_gg.get("/rest/gateway-settings")
    key = "add_alarm_line_from_line_test_packet"
    try:
        with EventStream(request.getfixturevalue(who), "gateway-settings") as stream:
            reported = stream.wait("gateway-settings", timeout=5)
            if who == "dev_gg":
                assert reported is not None and reported.data == found, "the settings are reported to a subscriber"
            else:
                assert reported is None, "the settings are for administrators"
            stream._send({"event": "gateway-settings", "data": dict(found, **{key: not found[key]})})
            time.sleep(2)
        assert dev_gg.get("/rest/gateway-settings") == found
    finally:
        if dev_gg.get("/rest/gateway-settings") != found:
            dev_gg.post("/rest/gateway-settings", found)


@pytest.mark.parametrize("event, path", [("gateway-settings", "/rest/gateway-settings"),
                                         ("cc1101-pins", "/rest/cc1101-pins")])
def test_what_only_administrators_read_is_not_reported_to_other_users(dev_gg, guest_gg, event, path):
    """Up to v1.7.0 every signed-in user got these two states by subscribing, while their REST endpoints
    answer administrators only."""
    assert guest_gg.request("GET", path).status_code == 401
    with EventStream(guest_gg, event, "rssi") as stream:
        assert stream.wait("rssi", timeout=5 * RSSI_EVERY_S) is not None, "the connection itself works"
        time.sleep(2)
        assert not stream.since(0, event), "reported to a user who is no administrator"
    with EventStream(dev_gg, event) as stream:
        reported = stream.wait(event, timeout=5)
        assert reported is not None and reported.data == dev_gg.get(path)


def test_features_event_carries_the_flags(dev_gg):
    """Up to v1.7.0 the event carried no data (null)."""
    with EventStream(dev_gg, "features") as stream:
        event = stream.wait("features", timeout=5)
        assert event is not None, "no features event after subscribing"
        assert event.data == dev_gg.get("/rest/features")


def test_features_answer_goes_to_the_new_subscriber_only(dev_gg, guest_gg):
    """Up to v1.7.0 every subscription sent the flags to all subscribers again."""
    with EventStream(dev_gg, "features") as first:
        assert first.wait("features", timeout=5) is not None
        t = time.time()
        with EventStream(guest_gg, "features") as second:
            assert second.wait("features", since=t, timeout=5) is not None
            time.sleep(1)
            assert not first.since(t, "features"), "the first subscriber got the answer to the second one"


def test_two_connections_get_the_same_events(dev_gg, guest_gg):
    with EventStream(dev_gg, "rssi") as first, EventStream(guest_gg, "rssi") as second:
        assert first.wait("rssi", timeout=5 * RSSI_EVERY_S) is not None
        assert second.wait("rssi", timeout=5 * RSSI_EVERY_S) is not None
