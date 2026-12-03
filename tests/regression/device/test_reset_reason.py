"""The reason of the last restart: in the system status, in the MQTT diagnostics state and as the Home
Assistant sensor "Last Reset Reason". Restarts the gateway once.
"""
import json
import time

import pytest

pytestmark = [pytest.mark.device, pytest.mark.slow]

SOFTWARE_RESET = "Software reset via esp_restart"
TEXTS = [
    "Reset reason can not be determined", "Reset due to power-on event",
    "Reset by external pin (not applicable for ESP32)", SOFTWARE_RESET, "Software reset due to exception/panic",
    "Reset (software or hardware) due to interrupt watchdog", "Reset due to task watchdog",
    "Reset due to other watchdogs", "Reset after exiting deep sleep mode", "Brownout reset (software or hardware)",
    "Reset over SDIO", "Reset by USB peripheral", "Reset by JTAG", "Reset due to efuse error",
    "Reset due to power glitch detected", "Reset due to CPU lock up (double exception)", "Unknown reset reason",
]


@pytest.fixture(scope="module")
def watch(broker, dev_gg):
    """Everything Dev-GG publishes for its own Home Assistant device."""
    with broker.watch("homeassistant/+/genius-gateway-%s/#" % dev_gg.mac_id,  # discovery configs
                      "homeassistant/genius-gateway-%s/#" % dev_gg.mac_id) as w:  # states

        time.sleep(3)  # the retained configs arrive
        yield w


@pytest.fixture(scope="module")
def config(watch):
    message = watch.wait_suffix("/reset_reason/config", timeout=5)
    assert message is not None and message.retained, "discovery config of the sensor is retained on the broker"
    return json.loads(message.payload)


@pytest.fixture(scope="module")
def state_topic(config):
    return config["~"] + "/diagnostics/state"


def test_system_status_shows_one_of_the_fixed_texts(dev_gg):
    assert dev_gg.system_status()["cpu_reset_reason"] in TEXTS


def test_discovery_config_describes_an_enum_sensor(config, dev_gg):
    assert config["name"] == "Last Reset Reason"
    assert config["entity_category"] == "diagnostic"
    assert config["icon"] == "mdi:restart-alert"
    assert config["device_class"] == "enum"
    assert config["options"] == TEXTS
    assert "state_class" not in config and "unit_of_measurement" not in config, "not allowed for an enum"
    assert config["state_topic"] == "~/diagnostics/state"
    assert config["value_template"] == "{{value_json.reset_reason}}"
    assert config["unique_id"] == "genius-gateway-%s_main_reset_reason" % dev_gg.mac_id
    assert isinstance(config["device"], dict)


@pytest.mark.parametrize("sensor", ["status", "free_heap", "core_temp"])
def test_other_diagnostic_sensors_are_announced(watch, config, sensor):
    assert watch.wait_suffix("/%s/config" % sensor, timeout=5) is not None


def test_diagnostics_state_carries_the_reason(watch, state_topic, dev_gg):
    message = watch.wait(state_topic, since=time.time() - 5, timeout=75)  # published every 60 s
    assert message is not None, "diagnostics state arrives"
    state = json.loads(message.payload)
    assert state["reset_reason"] == dev_gg.system_status()["cpu_reset_reason"]
    assert state["state"] == "online"
    assert "free_heap_percent" in state and "core_temp" in state


@pytest.mark.ha
def test_home_assistant_shows_the_reason_as_enum(ha, config, dev_gg):
    entity = ha.entity_by_unique_id(config["unique_id"])
    assert entity is not None, "Home Assistant has the entity"
    state = ha.state(entity["entity_id"])
    assert state["state"] == dev_gg.system_status()["cpu_reset_reason"]
    assert state["attributes"]["device_class"] == "enum"
    assert state["attributes"]["options"] == TEXTS
    assert state["attributes"]["friendly_name"].endswith("Last Reset Reason")


@pytest.fixture(scope="module")
def restarted(dev_gg, watch):
    """One restart from the REST API; returns the time of the command."""
    at = time.time()
    dev_gg.restart()
    return at


def test_restart_is_reported_as_software_reset(dev_gg, restarted):
    assert dev_gg.system_status()["cpu_reset_reason"] == SOFTWARE_RESET


def test_restart_reaches_the_diagnostics_state(watch, state_topic, restarted):
    message = watch.wait(state_topic, since=restarted + 5, timeout=120)
    assert message is not None, "diagnostics state after the restart"
    assert json.loads(message.payload)["reset_reason"] == SOFTWARE_RESET


@pytest.mark.ha
def test_restart_reaches_home_assistant(ha, config, restarted):
    entity = ha.entity_by_unique_id(config["unique_id"])
    assert ha.wait_state(entity["entity_id"], SOFTWARE_RESET, timeout=120) == SOFTWARE_RESET
