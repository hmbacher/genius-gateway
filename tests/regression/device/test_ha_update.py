"""The Home Assistant update entity of the gateway: announced as a firmware update, its state names the running
firmware and the latest release on GitHub, and Home Assistant shows the same. Read only - the install topic is
never written to.
"""
import json
import time

import pytest

pytestmark = pytest.mark.device


@pytest.fixture(scope="module")
def retained(broker, dev_gg):
    found = broker.retained("homeassistant/update/genius-gateway-%s/firmware/config" % dev_gg.mac_id, 3)
    assert len(found) == 1 and next(iter(found.values())), "the discovery config is retained"
    config = json.loads(next(iter(found.values())))
    state_topic = config["~"] + config["state_topic"][1:]
    states = broker.retained(state_topic, 3)
    assert states.get(state_topic), "the state is retained"
    return config, json.loads(states[state_topic])


@pytest.fixture(scope="module")
def release(dev_gg):
    """The latest release as the gateway reads it from GitHub, with its name from the list of all releases."""
    latest = dev_gg.get("/rest/github-release", timeout=30)
    assert latest["success"] is True
    listed = dev_gg.get("/rest/github-release?all=true", timeout=30)["releases"]
    latest["name"] = next((r.get("name") for r in listed if r["tag_name"].lstrip("v") == latest["version"]), None)
    return latest


def test_update_entity_is_announced(retained, dev_gg):
    config, _ = retained
    assert config["name"] == "Firmware Update"
    assert config["unique_id"] == "genius-gateway-%s_main_firmware_update" % dev_gg.mac_id
    assert config["device_class"] == "firmware"
    assert config["state_topic"] == "~/update/state"
    assert config["command_topic"] == "~/update/install" and config["payload_install"] == "INSTALL"
    assert config["availability_mode"] == "all" and config["availability"], "unavailable while offline"


def test_update_state_names_firmware_and_latest_release(retained, release, dev_gg):
    _, state = retained
    assert state["installed_version"] == dev_gg.system_status()["firmware_version"]
    assert state["latest_version"] == release["version"]
    assert state["in_progress"] is False
    assert state["release_url"].endswith("/releases/latest") and state["release_url"].startswith("https://github.com/")
    if release["name"]:
        assert state["title"] == release["name"], "the name of the release"


@pytest.mark.ha
def test_home_assistant_shows_the_update(ha, retained, release, dev_gg):
    config, state = retained
    entity = ha.entity_by_unique_id(config["unique_id"])
    assert entity is not None
    shown = ha.state(entity["entity_id"])
    assert shown["state"] == ("on" if release["update_available"] else "off")
    attributes = shown["attributes"]
    assert attributes["installed_version"] == state["installed_version"]
    assert attributes["latest_version"] == state["latest_version"]
    assert attributes["device_class"] == "firmware"
    assert attributes["supported_features"] & 1, "can be installed from Home Assistant"
    assert attributes["in_progress"] is False
