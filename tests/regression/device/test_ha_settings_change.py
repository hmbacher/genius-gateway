"""Changing the Home Assistant settings of Dev-GG: integration off and on, another discovery prefix, another device
name. Only Dev-GG's own device in Home Assistant is affected; the other prefix lies below gg-test/. Every
setting is put back, and the entities of Dev-GG must have their entity IDs of before (Hans 2026-11-29: settings
that move Dev-GG's entities may be tested).
"""
import json
import time

import pytest

from bench.broker import TEST_PREFIX

pytestmark = [pytest.mark.device, pytest.mark.ha, pytest.mark.slow]

HA_SETTINGS = "/rest/haSettings"
OTHER_PREFIX = TEST_PREFIX + "discovery/"


def own_configs(broker, prefix, mac):
    """Retained discovery configs of Dev-GG's own device under `prefix`."""
    found = broker.retained(prefix + "+/genius-gateway-%s/+/config" % mac, 4)
    return {t: p for t, p in found.items() if p}


def entity_ids(ha, mac):
    """unique_id -> entity_id of Dev-GG's own entities in Home Assistant."""
    start = "genius-gateway-%s_main_" % mac
    return {e["unique_id"]: e["entity_id"] for e in ha.entities() if str(e.get("unique_id", "")).startswith(start)}


def wait(condition, timeout=30):
    end = time.time() + timeout
    while True:
        result = condition()
        if result or time.time() > end:
            return result
        time.sleep(1)


@pytest.fixture(scope="module")
def before(dev_gg, ha, broker):
    settings = dev_gg.get(HA_SETTINGS)
    if not settings["enabled"]:
        pytest.skip("the Home Assistant integration of Dev-GG is off")
    ids = entity_ids(ha, dev_gg.mac_id)
    assert ids, "Home Assistant has the entities of Dev-GG"
    yield {"settings": settings, "ids": ids, "prefix": settings["discovery_prefix"]}
    if dev_gg.get(HA_SETTINGS) != settings:
        dev_gg.post(HA_SETTINGS, settings)
        time.sleep(10)


def back_as_before(dev_gg, ha, broker, before):
    dev_gg.post(HA_SETTINGS, before["settings"])
    assert wait(lambda: len(own_configs(broker, before["prefix"], dev_gg.mac_id)) >= len(before["ids"])), \
        "the configs are published again"
    assert wait(lambda: entity_ids(ha, dev_gg.mac_id) == before["ids"]), "the entity IDs of before"


def test_integration_off_removes_the_device_and_on_brings_it_back(dev_gg, ha, broker, before):
    dev_gg.post(HA_SETTINGS, dict(before["settings"], enabled=False))
    try:
        assert wait(lambda: not own_configs(broker, before["prefix"], dev_gg.mac_id)), "configs cleared"
        assert wait(lambda: not entity_ids(ha, dev_gg.mac_id)), "Home Assistant removed the entities"
    finally:
        back_as_before(dev_gg, ha, broker, before)


def test_other_discovery_prefix_moves_the_configs(dev_gg, ha, broker, before):
    dev_gg.post(HA_SETTINGS, dict(before["settings"], discovery_prefix=OTHER_PREFIX))
    try:
        assert wait(lambda: own_configs(broker, OTHER_PREFIX, dev_gg.mac_id)), "configs under the new prefix"
        assert wait(lambda: not own_configs(broker, before["prefix"], dev_gg.mac_id)), "and gone from the old one"
        moved = own_configs(broker, OTHER_PREFIX, dev_gg.mac_id)
        assert all(json.loads(p)["~"].startswith(OTHER_PREFIX) for p in moved.values()), "states below it too"
    finally:
        back_as_before(dev_gg, ha, broker, before)
        cleared = own_configs(broker, OTHER_PREFIX, dev_gg.mac_id)
        assert cleared == {}, "nothing left under the other prefix"


def test_device_name_reaches_home_assistant_without_new_entity_ids(dev_gg, ha, broker, before):
    name = "Regression Gateway Name"
    dev_gg.post(HA_SETTINGS, dict(before["settings"], device_name=name))
    try:
        def shown():
            device = next((d for d in ha.devices()
                           if ["mqtt", "genius-gateway-%s" % dev_gg.mac_id] in d.get("identifiers", [])), None)
            return device and device.get("name") == name
        assert wait(shown), "Home Assistant shows the new name"
        assert entity_ids(ha, dev_gg.mac_id) == before["ids"], "the entity IDs stay"
    finally:
        back_as_before(dev_gg, ha, broker, before)
