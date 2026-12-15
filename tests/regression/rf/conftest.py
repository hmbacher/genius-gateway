"""Radio tests: frames of made-up radio modules, sent by the simulator (fixture `simulator` in the conftest.py
above). They only run while Prod-GG is off."""
import time

import pytest

from bench import haid
from bench.cleanup import remove_test_data


def pytest_collection_modifyitems(items):
    for item in items:
        if "/rf/" in item.nodeid.replace("\\", "/") or item.nodeid.startswith("rf/"):
            item.add_marker(pytest.mark.rf)


@pytest.fixture(scope="module")
def made_up(dev_gg, ha_or_none):
    """Add made-up smoke detectors for the tests of one file: made_up(device) with a bench.testdata device.
    They are removed afterwards, with the made-up alarm lines the gateway learned from their frames."""
    locations = []

    def add(device):
        dev_gg.put_device(device)
        locations.append(device["location"])
        time.sleep(1)
        return device

    yield add
    remove_test_data(dev_gg, ha_or_none, locations)


def device_events(dev_gg, device_id):
    return dev_gg.device(device_id).get("events", [])


def status_of(dev_gg, device_id):
    """{flag: state} of a smoke detector."""
    return {s["flag"]: s for s in dev_gg.device(device_id).get("status", [])}


def wait_for(condition, timeout=15, interval=0.3):
    """Poll until condition() returns something true; returns that, or the last result."""
    end = time.time() + timeout
    while True:
        result = condition()
        if result or time.time() >= end:
            return result
        time.sleep(interval)


def ha_entity(ha, device_id, obj):
    """entity_id of a smoke detector's entity in Home Assistant, by the end of its unique_id."""
    unique_id = "%s_%s" % (haid.detector(device_id), obj)
    entity = next((e for e in ha.entities() if e.get("unique_id") == unique_id), None)
    return entity["entity_id"] if entity else None
