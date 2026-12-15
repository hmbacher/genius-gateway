"""Entity IDs that follow the location of a smoke detector (Home Assistant option "Update entity IDs when a
detector's location changes"): the IDs are built from the location, a new location renames them, a change
that gives the same IDs does not, and a detector without a usable location gets IDs from its serial number.

Runs only where the option is already on - the suite never switches it, as switching it renames every
smoke detector of Dev-GG. A made-up smoke detector only; it is deleted with its Home Assistant areas.
"""
import json
import time

import pytest

from bench import haid, testdata
from bench.cleanup import remove_test_data
from bench.events import EventStream

pytestmark = [pytest.mark.device, pytest.mark.ha]

DEVICE = 900261
SERIAL = 80000000 + DEVICE
LOCATIONS = ["Regression Küche Eins", "Regression Rename Zwei", "regression rename zwei", "---"]
RENAME_STEPS = ["started", "removing", "waiting", "publishing", "sent"]


@pytest.fixture(scope="module")
def bench(dev_gg, broker, ha):
    if not dev_gg.get("/rest/haSettings").get("rename_entity_ids"):
        pytest.skip("the option is off on Dev-GG - the suite does not switch it")
    with broker.watch("homeassistant/+/%s/#" % haid.detector(DEVICE)) as watch, \
            EventStream(dev_gg, "ha-entity-rename") as events:
        yield watch, events
        remove_test_data(dev_gg, ha, LOCATIONS)


def _entities(ha):
    """{unique_id: entity_id} of the made-up detector in Home Assistant."""
    prefix = haid.detector(DEVICE) + "_"
    return {e["unique_id"]: e["entity_id"] for e in ha.entities() if str(e.get("unique_id", "")).startswith(prefix)}


def _wait_entities(ha, prefix, timeout=40):
    """Wait until every entity of the detector has an ID starting with `prefix`. Returns them."""
    end = time.time() + timeout
    found = {}
    while time.time() < end:
        found = _entities(ha)
        if len(found) >= 3 and all(eid.split(".", 1)[1].startswith(prefix + "_") for eid in found.values()):
            return found
        time.sleep(1)
    return found


def _configs(watch, since=0.0):
    return {m.topic: json.loads(m.payload) for m in watch.since(since) if m.topic.endswith("/config") and m.payload}


def _set_location(dev_gg, location):
    device = dev_gg.device(DEVICE)
    dev_gg.put_device(dict(device, location=location))


def test_ids_are_built_from_the_location(bench, dev_gg, ha):
    watch, _ = bench
    t = time.time()
    dev_gg.put_device(testdata.detector(DEVICE, LOCATIONS[0]))
    found = _wait_entities(ha, "regression_kuche_eins")
    assert found and all(eid.split(".", 1)[1].startswith("regression_kuche_eins_") for eid in found.values()), found
    time.sleep(2)
    for topic, config in _configs(watch, t).items():
        component = topic.split("/")[1]
        assert config["default_entity_id"].startswith(component + ".regression_kuche_eins_"), topic
    device = next(d for d in ha.devices() if ["mqtt", haid.detector(DEVICE)] in d.get("identifiers", []))
    assert device["name"] == LOCATIONS[0], "the device is named after its location"


def test_new_location_renames_the_ids(bench, dev_gg, ha):
    _, events = bench
    before = _entities(ha)
    t = time.time()
    _set_location(dev_gg, LOCATIONS[1])
    sent = events.wait("ha-entity-rename", lambda d: d["state"] in ("sent", "failed"), since=t, timeout=60)
    assert sent is not None and sent.data["state"] == "sent"
    steps = [e.data["state"] for e in events.since(t, "ha-entity-rename")]
    assert steps == RENAME_STEPS
    assert all(e.data["count"] == 1 and e.data["detectors"] == [LOCATIONS[1]]
               for e in events.since(t, "ha-entity-rename"))
    after = _wait_entities(ha, "regression_rename_zwei")
    assert set(after) == set(before), "the same entities, under new IDs"
    assert all(eid.split(".", 1)[1].startswith("regression_rename_zwei_") for eid in after.values()), after


def test_change_that_gives_the_same_ids_renames_nothing(bench, dev_gg, ha):
    _, events = bench
    before = _entities(ha)
    t = time.time()
    _set_location(dev_gg, LOCATIONS[2])
    time.sleep(10)
    assert not events.since(t, "ha-entity-rename"), "no rename"
    assert _entities(ha) == before


def test_location_without_letters_falls_back_to_the_serial_number(bench, dev_gg, ha):
    _, events = bench
    t = time.time()
    _set_location(dev_gg, LOCATIONS[3])
    sent = events.wait("ha-entity-rename", lambda d: d["state"] in ("sent", "failed"), since=t, timeout=60)
    assert sent is not None and sent.data["state"] == "sent"
    prefix = "genius_%d" % SERIAL
    found = _wait_entities(ha, prefix)
    assert all(eid.split(".", 1)[1].startswith(prefix + "_") for eid in found.values()), found
