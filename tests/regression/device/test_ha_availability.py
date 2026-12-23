"""Home Assistant shows the entities of the gateway, its smoke detectors and its alarm lines as unavailable
while the gateway is offline, and as before once it is back. Only the Status sensor stays available: it is the
one that says "offline" (issue #31).

A made-up smoke detector on a made-up alarm line; restarts Dev-GG once (a restart publishes "offline" first).
"""
import json
import threading
import time

import pytest

from bench import haid, testdata
from bench.cleanup import remove_test_data

pytestmark = [pytest.mark.device, pytest.mark.ha, pytest.mark.slow]

DEVICE = 900271
LINE = 0x7E57A1B8
LOCATION = "Regression Availability"


def _expand(topic, config):
    return config.get("~", "") + topic[1:] if topic.startswith("~") else topic


@pytest.fixture(scope="module")
def made_up(dev_gg, ha, register_lines):
    register_lines(dev_gg.lines() + [testdata.alarm_line("Regression availability", LINE)])
    time.sleep(2)
    dev_gg.put_device(testdata.detector(DEVICE, LOCATION, line_id=LINE))
    time.sleep(8)  # published by the HA publish task
    yield
    remove_test_data(dev_gg, ha, [LOCATION])
    dev_gg.wait_settled()


@pytest.fixture(scope="module")
def configs(broker, dev_gg, made_up):
    """Discovery configs of the gateway, the made-up detector and the made-up line: {topic: config}."""
    detector, line = "/%s/" % haid.detector(DEVICE), "/%s/" % haid.line(LINE)
    mine = ("/genius-gateway-%s/" % dev_gg.mac_id, detector, line)
    found = {t: json.loads(p) for t, p in broker.retained("homeassistant/+/+/+/config", 4).items()
             if p and any(m in t for m in mine)}
    assert any(detector in t for t in found) and any(line in t for t in found)
    return found


@pytest.fixture(scope="module")
def status_topic(configs, dev_gg):
    topic, config = next((t, c) for t, c in configs.items()
                         if t.endswith("/genius-gateway-%s/status/config" % dev_gg.mac_id))
    return _expand(config["state_topic"], config)


def test_every_entity_follows_the_status_topic(configs, status_topic):
    for topic, config in configs.items():
        if _expand(config.get("state_topic", ""), config) == status_topic:
            assert "availability" not in config, "the Status sensor itself is always available"
            continue
        topics = [_expand(a["topic"], config) for a in config.get("availability", [])]
        assert status_topic in topics, topic
        assert config.get("availability_mode") == "all", topic


@pytest.fixture(scope="module")
def entities(ha, configs, status_topic):
    """entity_id -> True for the Status sensor, False for every other entity of the configs."""
    unique = {c["unique_id"]: _expand(c.get("state_topic", ""), c) == status_topic for c in configs.values()}
    end = time.time() + 30
    while True:
        found = {e["unique_id"]: e["entity_id"] for e in ha.entities() if e.get("unique_id") in unique}
        if len(found) == len(unique) or time.time() > end:
            break
        time.sleep(2)
    assert sorted(found) == sorted(unique), "Home Assistant has every entity"
    return {found[u]: is_status for u, is_status in unique.items()}


def _states(ha, entity_ids):
    r = ha.session.get(ha.base + "/api/states", timeout=15)
    r.raise_for_status()
    return {s["entity_id"]: s["state"] for s in r.json() if s["entity_id"] in entity_ids}


@pytest.fixture(scope="module")
def restart(ha, dev_gg, entities):
    """The states before the restart, every poll of Home Assistant during it (0.5 s apart), and the states
    once everything is available again that was available before."""
    before = _states(ha, entities)
    assert len(before) == len(entities)
    polls, stop = [], threading.Event()

    def poll():
        while not stop.is_set():
            try:
                polls.append(_states(ha, entities))
            except Exception:  # noqa: BLE001 - a missed poll is no failure
                pass
            stop.wait(0.5)

    poller = threading.Thread(target=poll, daemon=True)
    poller.start()
    try:
        dev_gg.restart()
        end = time.time() + 120
        while time.time() < end:
            now = _states(ha, entities)
            if all((now.get(e) == "unavailable") == (before[e] == "unavailable") for e in entities):
                break
            time.sleep(1)
    finally:
        stop.set()
        poller.join(5)
    return {"before": before, "polls": polls, "after": _states(ha, entities)}


def test_status_sensor_says_offline_and_stays_available(restart, entities):
    status = next(e for e, is_status in entities.items() if is_status)
    assert restart["before"][status] == "online"
    seen = [p[status] for p in restart["polls"] if status in p]
    assert "offline" in seen, "Home Assistant saw the gateway offline"
    assert "unavailable" not in seen


def test_every_other_entity_is_unavailable_while_offline(restart, entities):
    status = next(e for e, is_status in entities.items() if is_status)
    offline = [p for p in restart["polls"] if p.get(status) == "offline"]
    assert offline
    never = [e for e, is_status in entities.items()
             if not is_status and not any(p.get(e) == "unavailable" for p in offline)]
    assert never == [], "available although the gateway is offline"


def test_entities_are_back_after_the_restart(restart, entities):
    before, after = restart["before"], restart["after"]
    status = next(e for e, is_status in entities.items() if is_status)
    assert after[status] == "online"
    changed = [e for e in entities if (after[e] == "unavailable") != (before[e] == "unavailable")]
    assert changed == [], "not as available as before the restart"
