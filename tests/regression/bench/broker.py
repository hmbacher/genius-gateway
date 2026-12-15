"""MQTT broker access: read retained topics, watch live messages, plant test topics."""
import itertools
import time

import paho.mqtt.client as mqtt

# The only place on the broker the suite itself publishes to ...
TEST_PREFIX = "gg-test/"
# ... except Home Assistant discovery for gateways that do not exist: their made-up MAC starts like this.
MADE_UP_MAC_PREFIX = "decaf"
_ids = itertools.count(1)


class Message:
    __slots__ = ("time", "topic", "payload", "retained")

    def __init__(self, topic, payload, retained):
        self.time, self.topic, self.payload, self.retained = time.time(), topic, payload, retained

    def __repr__(self):
        return "Message(%r, %r%s)" % (self.topic, self.payload[:80], ", retained" if self.retained else "")


class Watch:
    """Everything published under some topic filters, with arrival times. Use as a context manager."""

    def __init__(self, broker, filters):
        self.messages = []
        self._client = broker.client("watch")
        self._client.on_connect = lambda c, u, f, rc, p=None: c.subscribe([(f_, 0) for f_ in filters])
        self._client.on_message = lambda c, u, m: self.messages.append(
            Message(m.topic, m.payload.decode("utf-8", "replace"), bool(m.retain)))
        self._client.connect(broker.host, broker.port, keepalive=30)
        self._client.loop_start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stop()

    def stop(self):
        self._client.loop_stop()
        self._client.disconnect()

    def since(self, t=0.0, prefix=""):
        return [m for m in self.messages if m.time >= t and m.topic.startswith(prefix)]

    def last(self, topic, since=0.0):
        """Payload of the last message on `topic`, None if there was none."""
        hits = [m for m in self.messages if m.topic == topic and m.time >= since]
        return hits[-1].payload if hits else None

    def wait(self, topic, value=None, since=0.0, timeout=15):
        """Wait for a message on `topic` (with payload `value`, if given). Returns it, or None."""
        end = time.time() + timeout
        while True:
            for m in self.messages:
                if m.time >= since and m.topic == topic and (value is None or m.payload == value):
                    return m
            if time.time() >= end:
                return None
            time.sleep(0.05)

    def wait_suffix(self, suffix, since=0.0, timeout=15, non_empty=True):
        """Wait for a message whose topic ends with `suffix`. Returns the newest one, or None."""
        end = time.time() + timeout
        while True:
            hits = [m for m in self.messages if m.time >= since and m.topic.endswith(suffix)
                    and (m.payload or not non_empty)]
            if hits:
                return hits[-1]
            if time.time() >= end:
                return None
            time.sleep(0.05)

    def quiet(self, prefix, idle=2.5, timeout=40, since=0.0):
        """Wait until nothing arrived under `prefix` for `idle` seconds. Returns the time of the last message."""
        end = time.time() + timeout
        while time.time() < end:
            got = [m.time for m in self.messages if m.topic.startswith(prefix) and m.time >= since]
            if got and time.time() - got[-1] >= idle:
                return got[-1]
            time.sleep(0.2)
        return None


class Broker:
    def __init__(self, host, port=1883, username=None, password=None):
        self.host, self.port, self.username, self.password = host, int(port or 1883), username, password

    def client(self, name):
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                        client_id="gg-regression-%s-%d-%d" % (name, time.time() % 100000, next(_ids)))
        if self.username:
            c.username_pw_set(self.username, self.password or None)
        return c

    def watch(self, *filters):
        return Watch(self, filters)

    def retained(self, topic_filter, seconds=2.5):
        """What a new subscriber gets on `topic_filter`: the retained messages, as {topic: payload}."""
        with self.watch(topic_filter) as w:
            time.sleep(seconds)
            return {m.topic: m.payload for m in w.messages if m.retained}

    def gateway_status(self, mac):
        """`online` / `offline` from the status topic of the gateway with this MAC, None if there is none."""
        topic = "genius-gateway/%s/status" % mac
        return self.retained(topic).get(topic)

    def plant(self, topics):
        """Publish retained test topics ({topic: payload}; an empty payload clears one).
        Only ever below gg-test/ - the suite does not write anywhere else on the broker."""
        for topic in topics:
            assert topic.startswith(TEST_PREFIX), "the suite only publishes below %s, not %s" % (TEST_PREFIX, topic)
        c = self.client("plant")
        c.connect(self.host, self.port, keepalive=30)
        c.loop_start()
        for topic, payload in topics.items():
            c.publish(topic, payload.encode(), qos=1, retain=True).wait_for_publish(5)
        c.loop_stop()
        c.disconnect()

    def clear_leftovers(self, topics, dev_mac):
        """Clear retained topics the device under test left of made-up smoke detectors and alarm lines - only
        topics bench.cleanup.leftovers_of_made_up_devices() picked, never those of another gateway."""
        from .cleanup import is_made_up
        for topic in topics:
            assert is_made_up(topic), "not a topic of a made-up device: %s" % topic
            assert topic.startswith("homeassistant/") and ("/genius-gateway-%s/" % dev_mac in topic
                                                           or topic.endswith("/config")), topic
        c = self.client("leftovers")
        c.connect(self.host, self.port, keepalive=30)
        c.loop_start()
        for topic in topics:
            c.publish(topic, b"", qos=1, retain=True).wait_for_publish(5)
        c.loop_stop()
        c.disconnect()

    def publish_for_made_up_gateway(self, topics, mac, pause=0.0):
        """Publish retained Home Assistant discovery messages ({topic: payload}, in order; an empty payload
        clears) for a gateway that does not exist. Every topic must carry its made-up MAC - the suite never
        publishes discovery for a real device. The one exception is what a release up to v1.7.0 announced
        without the gateway in the topic: the config of a made-up smoke detector or alarm line, and then it
        has to read from the topics of the made-up gateway."""
        from .cleanup import is_made_up
        assert mac.startswith(MADE_UP_MAC_PREFIX) and len(mac) == 12, "not a made-up MAC: %s" % mac
        for topic, payload in topics.items():
            old_sub_device = is_made_up(topic) and topic.endswith("/config") and (payload == "" or mac in payload)
            assert topic.startswith("homeassistant/") and (mac in topic or old_sub_device), \
                "not a topic of the made-up gateway: %s" % topic
        c = self.client("made-up")
        c.connect(self.host, self.port, keepalive=30)
        c.loop_start()
        for topic, payload in topics.items():
            c.publish(topic, payload.encode(), qos=1, retain=True).wait_for_publish(5)
            if pause:
                time.sleep(pause)
        c.loop_stop()
        c.disconnect()
