"""What Home Assistant makes of an upgrade - tried on gateways that do not exist.

Home Assistant remembers every entity it ever had, by its unique_id, and gives a returning one its old
entity ID. Whether an upgrade keeps the entity IDs therefore depends on what Home Assistant has seen of
the gateway before - on its history. Here the discovery messages recorded from the device under test are
published again for a gateway with a made-up MAC address, after Home Assistant was given a history for
that MAC. The MAC is a new one every time: a used one would bring its own history.
"""
import json
import re
import secrets
import time

from .broker import MADE_UP_MAC_PREFIX
from .cleanup import is_made_up

SETTLE = 3.0  # Home Assistant registers and drops entities within this time

# The gateway's own entities as releases up to v1.2.x announced them, taken from the v1.2.1 sources:
# device "Genius Gateway" (no MAC in the name), node and unique_id base genius-gateway-<mac>.
V1_2_ENTITIES = [  # component, object ID of the topic, end of the unique_id, name
    ("sensor", "status", "status", "Status"),
    ("sensor", "free_heap", "free_heap", "Free Heap"),
    ("sensor", "core_temp", "core_temp", "Core Temperature"),
    ("button", "restart", "restart", "Restart"),
    ("update", "firmware", "firmware_update", "Firmware Update"),
    ("switch", "alert_unknown", "alert_unknown", "Alert on Unknown Detectors"),
    ("switch", "line_commissioning", "line_commissioning", "Add Line from Commissioning"),
    ("switch", "line_alarm", "line_alarm", "Add Line from Alarm"),
    ("switch", "line_test", "line_test", "Add Line from Line Test"),
]


def made_up_mac():
    return MADE_UP_MAC_PREFIX + secrets.token_hex(4)[:7]


def v1_2_configs(mac):
    """Discovery of the gateway's own entities as a release up to v1.2.x published it: {topic: payload}."""
    node = "genius-gateway-%s" % mac
    base = "homeassistant/genius-gateway/%s" % node
    configs = {}
    for component, obj, uid, name in V1_2_ENTITIES:
        config = {"name": name, "unique_id": "%s_%s" % (node, uid),
                  "device": {"identifiers": [node], "name": "Genius Gateway", "manufacturer": "Genius Gateway Project",
                             "model": "Genius Gateway"}}
        if component in ("sensor", "update"):
            config["state_topic"] = "%s/%s/state" % (base, obj)
        if component in ("button", "switch"):
            config["command_topic"] = "%s/%s/set" % (base, obj)
        configs["homeassistant/%s/%s/%s/config" % (component, node, obj)] = json.dumps(config)
    return configs


class History:
    """A gateway that does not exist, in Home Assistant."""

    def __init__(self, broker, ha, recorded_mac, recorded_prefix):
        self.broker, self.ha = broker, ha
        self.recorded_mac, self.recorded_prefix = recorded_mac, recorded_prefix
        self.mac = made_up_mac()
        self._published = set()
        self._areas = set()

    def _own(self, topic):
        """A discovery config of the gateway's own entities (not of its smoke detectors and alarm lines)."""
        return topic.endswith("/config") and re.search(r"/genius-gateway-[0-9a-f-]*%s/" % self.recorded_mac, topic)

    def _sub(self, topic):
        """A discovery config of a made-up smoke detector or alarm line of the gateway."""
        return topic.endswith("/config") and is_made_up(topic)

    def _wanted(self, topic, sub_devices):
        return self._own(topic) or (sub_devices and self._sub(topic))

    def translate(self, topic, payload):
        """A recorded message, for the made-up gateway and Home Assistant's own prefix."""
        def swap(text):
            return text.replace(self.recorded_prefix, "homeassistant/").replace(self.recorded_mac, self.mac)
        return swap(topic), swap(payload)

    def publish(self, topics, pause=0.0):
        self._published.update(topics)
        for payload in topics.values():
            # Home Assistant creates the area a config suggests for its device, and keeps it
            area = re.search(r'"(?:suggested_area|sa)"\s*:\s*"([^"]+)"', payload or "")
            if area:
                self._areas.add(area.group(1))
        self.broker.publish_for_made_up_gateway(topics, self.mac, pause)

    def announce_v1_2(self):
        self.publish(v1_2_configs(self.mac))
        time.sleep(SETTLE)

    def forget_v1_2(self):
        """The entities of that time were deleted: their configs are gone from the broker."""
        self.publish({topic: "" for topic in v1_2_configs(self.mac)})
        time.sleep(SETTLE)

    def announce_recorded(self, retained, sub_devices=False):
        """Publish the gateway's own configs out of a set of recorded retained messages - with those of
        its smoke detectors and alarm lines, if asked for. The gateway's own first: the others name it."""
        own = dict(self.translate(t, p) for t, p in sorted(retained.items()) if self._own(t))
        subs = dict(self.translate(t, p) for t, p in sorted(retained.items())
                    if sub_devices and self._sub(t) and not self._own(t))
        self.publish(own)
        if subs:
            time.sleep(SETTLE)
            self.publish(subs)
        time.sleep(SETTLE)

    def replay(self, traffic, longest_gap=5.0, sub_devices=False):
        """Publish recorded messages of the gateway's own entities in their order and rhythm - with those
        of its smoke detectors and alarm lines, if asked for."""
        last = None
        for message in traffic:
            if not self._wanted(message["topic"], sub_devices):
                continue
            if last is not None:
                time.sleep(min(max(message["t"] - last, 0.0), longest_gap))
            last = message["t"]
            topic, payload = self.translate(message["topic"], message["payload"])
            self.publish({topic: payload})
        time.sleep(SETTLE)

    def entity_ids(self):
        """What Home Assistant has registered for the made-up gateway: {unique_id: entity_id}."""
        return {e["unique_id"]: e["entity_id"] for e in self.ha.entities() if self.mac in str(e.get("unique_id"))}

    def by_object(self, unique_id_filter):
        """entity_id per entity of the gateway, for the unique IDs that contain `unique_id_filter`:
        {end of the unique_id (status, free_heap, ...): entity_id}."""
        found = {}
        for unique_id, entity_id in self.entity_ids().items():
            if unique_id_filter in unique_id:
                found[re.sub(r"^.*%s_(main_)?" % self.mac, "", unique_id)] = entity_id
        return found

    def sub_entities(self):
        """The entities Home Assistant has of the made-up smoke detectors and alarm lines:
        {(genius-<id> or genius-alarmline-<id>, end of the unique_id): (entity_id, id names the gateway)}.
        Up to v1.7.0 their unique IDs do not name the gateway - nothing else may announce made-up ones
        to Home Assistant meanwhile."""
        shape = re.compile(r"^(genius-(?:alarmline-)?\d+)(-%s)?_(.+)$" % self.mac)
        found = {}
        for e in self.ha.entities():
            m = shape.match(str(e.get("unique_id")))
            if m and is_made_up("/%s/" % m.group(1)):
                found[(m.group(1), m.group(3))] = (e["entity_id"], bool(m.group(2)))
        return found

    def remove(self):
        """Clear everything that was published for the made-up gateway. Returns what Home Assistant still
        has of it afterwards (should be nothing)."""
        if self._published:
            self.broker.publish_for_made_up_gateway({topic: "" for topic in sorted(self._published)}, self.mac)
        end = time.time() + 20
        while True:
            left = dict(self.entity_ids(), **{"%s_%s" % key: value[0] for key, value in self.sub_entities().items()})
            devices = [d for d in self.ha.devices() if self.mac in json.dumps(d.get("identifiers"))]
            if not (left or devices) or time.time() >= end:
                break
            time.sleep(2)
        # The areas Home Assistant created for the made-up smoke detectors: gone with them, unless they
        # were there before the run or hold something by now
        used = {x.get("area_id") for x in self.ha.devices() + self.ha.entities()}
        for area_id, name in self.ha.areas_by_id().items():
            if name in self._areas and area_id not in self.ha.found["areas"] and area_id not in used:
                self.ha.delete_area(area_id)
        return {"entities": sorted(left.values()), "devices": len(devices)}
