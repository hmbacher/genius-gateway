"""The Home Assistant update entity of the gateway: announced as a firmware update, its state names the running
firmware and the latest release on GitHub, and Home Assistant shows the same.

After a restart the gateway names no latest release until it has asked GitHub - "up to date" would be a guess.
And it installs only on the install command of Home Assistant: any other message on the install topic and a
retained one are ignored. Those two messages are sent by Home Assistant (its mqtt.publish service); the
retained one is removed again in any case.
"""
import json
import time

import pytest

from bench import github

pytestmark = [pytest.mark.device, pytest.mark.slow]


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
    latest = github.release(dev_gg)
    listed = github.release(dev_gg, all_releases=True)["releases"]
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
    # Home Assistant installs without a further question: breaking changes are named in the summary
    numbers = lambda version: tuple(int(n) for n in version.split("-")[0].split(".")[:3])  # noqa: E731
    if numbers(release["version"]) > numbers(state["installed_version"]):
        assert state["release_summary"] == "" or state["release_summary"].startswith("Contains breaking changes (v")
    else:
        assert state["release_summary"] == "", "no update to install: nothing to warn about"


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


# -- after a restart: nothing is claimed that was not checked -------------------------------------------------


CHECKED, PUBLISHED = "GitHub check complete", "Update state published"


@pytest.fixture(scope="module")
def after_restart(dev_gg, broker, serial_log, retained, release):
    """The states of the update entity after a restart, and what the gateway logged about them. The order of
    "asked GitHub" and "published" is taken from the log alone: during the start its lines come seconds late,
    but in order."""
    if not serial_log.available:
        pytest.skip("when the gateway asked GitHub is read from its serial log (DEV_GG_SERIAL_PORT)")
    config, _ = retained
    topic = config["~"] + config["state_topic"][1:]
    github.wait_for_budget()  # the gateway asks GitHub itself after the restart
    with broker.watch(topic) as watch:
        time.sleep(1)
        restarted = time.time()
        dev_gg.restart()
        checked = serial_log.wait_for(CHECKED, restarted, timeout=120)
        time.sleep(15)
        states = [json.loads(m.payload) for m in watch.since(restarted) if not m.retained and m.payload]
    log = [line for line in serial_log.lines_since(restarted) if CHECKED in line or PUBLISHED in line]
    dev_gg.wait_settled()
    return {"checked": checked, "states": states, "log": log}


def test_no_latest_release_is_named_before_github_was_asked(after_restart):
    """Home Assistant shows an update entity without a latest version as unknown - not as up to date."""
    assert after_restart["checked"], "the gateway asked GitHub after the restart"
    log = after_restart["log"]
    before = log[:next(i for i, line in enumerate(log) if CHECKED in line)]
    if not before:
        pytest.skip("this time the gateway had asked GitHub before it told Home Assistant anything")
    assert all("latest: not checked yet" in line for line in before), before
    unchecked = after_restart["states"][:len(before)]
    assert [state["latest_version"] for state in unchecked] == [None] * len(before)
    assert all(state["installed_version"] for state in unchecked)


def test_latest_release_is_named_once_github_answered(after_restart, release):
    assert after_restart["states"], "the state was published after the restart"
    assert after_restart["states"][-1]["latest_version"] == release["version"]
    assert "latest: %s" % release["version"] in after_restart["log"][-1]


# -- the install command ----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def install_messages(dev_gg, ha, broker, serial_log, retained):
    """What the gateway logs for messages on its install topic that are not the command of Home Assistant:
    a wrong payload, and - after a restart, when the broker delivers it anew - a retained one."""
    if not serial_log.available:
        pytest.skip("what the gateway does with the message is read from its serial log (DEV_GG_SERIAL_PORT)")
    config, _ = retained
    topic = config["~"] + config["command_topic"][1:]
    assert "/genius-gateway-%s/" % dev_gg.mac_id in topic, topic  # the install topic of Dev-GG, no other

    def publish(payload, retain):
        ha.call(type="call_service", domain="mqtt", service="publish",
                service_data={"topic": topic, "payload": payload, "retain": retain})

    seen = {"sketch size": dev_gg.system_status()["sketch_size"]}
    try:
        sent = time.time()
        publish("install now", False)
        seen["wrong payload"] = serial_log.wait_for("Update install command ignored", sent, timeout=15)

        publish(config["payload_install"], True)
        time.sleep(3)
        seen["retained on the broker"] = broker.retained(topic, 3).get(topic)
        restarted = time.time()
        dev_gg.restart()
        seen["retained"] = serial_log.wait_for("Update install command ignored: it is a retained", restarted, timeout=90)
        time.sleep(5)
        seen["started"] = [line for line in serial_log.lines_since(sent) if "starting OTA" in line]
    finally:
        publish("", True)
        time.sleep(3)
        seen["left on the broker"] = broker.retained(topic, 3).get(topic)
    dev_gg.wait_settled()
    seen["sketch size after"] = dev_gg.system_status()["sketch_size"]
    return seen


@pytest.mark.ha
def test_message_that_is_not_the_install_command_is_ignored(install_messages):
    assert install_messages["wrong payload"], "the gateway says that it ignores the message"
    assert "payload" in install_messages["wrong payload"]


@pytest.mark.ha
def test_retained_install_command_is_ignored(install_messages):
    """The broker delivers a retained message again at every connect: it must never start an update."""
    assert install_messages["retained on the broker"] == "INSTALL", "the retained command was there"
    assert install_messages["retained"], "the gateway says that it ignores the retained message"


@pytest.mark.ha
def test_no_update_was_started_and_nothing_is_left(install_messages):
    assert install_messages["started"] == []
    assert install_messages["sketch size after"] == install_messages["sketch size"]
    assert not install_messages["left on the broker"], "the retained message is removed again"
