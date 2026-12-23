"""Dev-GG and Prod-GG on one broker do not get in each other's way. Read only.

Up to v1.7.0 smoke detectors and alarm lines were announced as genius-<id>, without the gateway: a detector
both gateways had was one Home Assistant device, and it followed whichever gateway published last (seen on
2026-11-29 - Dev-GG had copies of Prod-GG's detectors, and the productive ones in Home Assistant read Dev-GG's
states). From v1.8.0 on a gateway announces them as genius-<id>-<its MAC>: those are its own
(test_ha_own_devices.py).
"""
import json
import re

import pytest

from bench.cleanup import is_made_up

pytestmark = pytest.mark.device

SUB_DEVICE = re.compile(r"^homeassistant/[^/]+/(genius-(?:alarmline-)?\d+(?:-([0-9a-f]{12}))?)/[^/]+/config$")


@pytest.fixture(scope="module")
def prod_mac(bench_env):
    mac = (bench_env.get("PROD_GG_MAC") or "").lower().replace(":", "")
    if not mac:
        pytest.skip("the bench names no Prod-GG (PROD_GG_MAC)")
    return mac


@pytest.fixture(scope="module")
def configs(broker):
    return {t: json.loads(p) for t, p in broker.retained("homeassistant/+/+/+/config", 5).items() if p}


def owner(config):
    """The MAC of the gateway whose topic tree the config reads from."""
    m = re.match(r"homeassistant/genius-gateway-([0-9a-f]{12})(/|$)", config.get("~", ""))
    return m.group(1) if m else None


@pytest.fixture(scope="module")
def sub_devices(configs):
    """genius-<id> / genius-alarmline-<id> (a gateway up to v1.7.0) or the same with -<mac> (from v1.8.0 on)
    -> MACs of the gateways that announce it."""
    found = {}
    for topic, config in configs.items():
        m = SUB_DEVICE.match(topic)
        if m:
            found.setdefault(m.group(1), set()).add(owner(config))
    return found


def test_dev_gg_announces_its_detectors_and_lines_under_ids_of_its_own(configs, dev_gg):
    """Nothing that reads from Dev-GG's topics is announced under an id another gateway could have, too."""
    of_dev_gg = {t: SUB_DEVICE.match(t).group(2) for t, c in configs.items()
                 if SUB_DEVICE.match(t) and owner(c) == dev_gg.mac_id}
    assert [t for t, mac in of_dev_gg.items() if mac != dev_gg.mac_id] == []


def test_every_sub_device_is_announced_by_one_gateway(sub_devices):
    shared = sorted(i for i, owners in sub_devices.items() if len(owners) > 1)
    assert shared == []


def test_an_id_with_a_gateway_in_it_is_announced_by_that_gateway(configs):
    for topic, config in configs.items():
        named = SUB_DEVICE.match(topic)
        if named and named.group(2):
            assert owner(config) == named.group(2), topic
            assert config["unique_id"].startswith(named.group(1) + "_"), topic
            assert config["device"]["identifiers"] == [named.group(1)], topic


def test_config_names_the_gateway_it_reads_from(configs):
    """The device is linked to the gateway (via_device) whose topics its entities read."""
    for topic, config in configs.items():
        if SUB_DEVICE.match(topic) and owner(config):
            assert config["device"]["via_device"] == "genius-gateway-" + owner(config), topic


def test_each_gateway_announces_only_itself_under_its_own_name(configs, dev_gg, prod_mac):
    for mac in (dev_gg.mac_id, prod_mac):
        own = {t: c for t, c in configs.items() if re.match(r"homeassistant/[^/]+/genius-gateway-%s/" % mac, t)}
        assert own, "configs of genius-gateway-%s" % mac
        for topic, config in own.items():
            assert owner(config) == mac, topic
            assert config["unique_id"].startswith("genius-gateway-%s_main_" % mac), topic
            assert ["genius-gateway/%s/status" % mac] == [a["topic"] for a in config.get("availability", [])
                                                         if a["topic"].startswith("genius-gateway/")] \
                or config.get("state_topic") == "genius-gateway/%s/status" % mac, topic


def test_no_made_up_data_in_prod_gg_topics(broker, prod_mac, configs):
    tree = broker.retained("homeassistant/genius-gateway-%s/#" % prod_mac, 4)
    assert [t for t, p in tree.items() if p and is_made_up(t)] == []
    assert [t for t, c in configs.items() if owner(c) == prod_mac and is_made_up(t)] == []


@pytest.mark.ha
def test_home_assistant_files_each_device_under_the_gateway_that_announces_it(ha, sub_devices, dev_gg, prod_mac):
    devices = ha.devices()
    gateway = {}
    for d in devices:
        for domain, ident in (tuple(i) for i in d.get("identifiers", []) if len(i) == 2):
            m = re.match(r"genius-gateway-([0-9a-f]{12})$", str(ident))
            if domain == "mqtt" and m:
                gateway[d["id"]] = m.group(1)
    wrong = []
    for d in devices:
        via = gateway.get(d.get("via_device_id"))
        if via not in (dev_gg.mac_id, prod_mac):
            continue
        for domain, ident in (tuple(i) for i in d.get("identifiers", []) if len(i) == 2):
            owners = sub_devices.get(str(ident))
            if domain == "mqtt" and owners and via not in owners:
                wrong.append(ident)
    assert wrong == [], "Home Assistant files them under another gateway than the one that announces them"
