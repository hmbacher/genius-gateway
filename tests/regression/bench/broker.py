"""MQTT broker access: read retained topics, listen for live messages."""
import time

import paho.mqtt.client as mqtt


class Broker:
    def __init__(self, host, port=1883, username=None, password=None):
        self.host, self.port, self.username, self.password = host, int(port or 1883), username, password

    def _client(self, name):
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="gg-regression-" + name)
        if self.username:
            c.username_pw_set(self.username, self.password or None)
        return c

    def collect(self, topic_filter, seconds=3.0, name="collect"):
        """All messages on `topic_filter` within `seconds`: list of (topic, payload, retained)."""
        got = []
        c = self._client(name)
        c.on_connect = lambda cl, u, f, rc, p=None: cl.subscribe(topic_filter, qos=0)
        c.on_message = lambda cl, u, m: got.append((m.topic, m.payload.decode("utf-8", "replace"), bool(m.retain)))
        c.connect(self.host, self.port, keepalive=20)
        c.loop_start()
        time.sleep(seconds)
        c.loop_stop()
        c.disconnect()
        return got

    def retained(self, topic_filter, seconds=3.0):
        """Retained messages on `topic_filter` as {topic: payload}."""
        return {t: p for t, p, retained in self.collect(topic_filter, seconds, "retained") if retained}

    def gateway_status(self, mac):
        """`online` / `offline` from the status topic of the gateway with this MAC, None if there is none."""
        topic = "genius-gateway/%s/status" % mac
        return self.retained(topic, 2.5).get(topic)
