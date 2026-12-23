"""Runs last: the bench is in the state the run found it in."""
import time

import pytest

from bench import testdata
from bench.cleanup import leftovers_of_made_up_devices, made_up_in_survey
from bench.snapshot import differences, gateway_configuration

pytestmark = pytest.mark.bench


def test_no_made_up_detectors_or_lines_on_dev_gg(dev_gg):
    assert [d["id"] for d in dev_gg.devices() if testdata.is_made_up(d)] == []
    assert [line["id"] for line in dev_gg.lines() if testdata.is_test_line(line["id"])] == []


def test_no_made_up_radio_modules_in_the_radio_survey(dev_gg):
    assert made_up_in_survey(dev_gg) == []


def test_dev_gg_configuration_is_as_found(dev_gg):
    assert differences(dev_gg.found, gateway_configuration(dev_gg)) == []


def test_nothing_of_the_suite_is_retained_on_the_broker(broker):
    assert broker.retained("gg-test/#") == {}


def test_gateway_cleared_the_topics_of_deleted_devices(broker, dev_gg):
    """Dev-GG clears the retained topics of a smoke detector or alarm line it deletes. What is left of the
    made-up ones means it did not - Home Assistant then keeps showing a device that is gone."""
    assert leftovers_of_made_up_devices(broker.retained("homeassistant/#", 5), dev_gg.mac_id) == []


@pytest.mark.ha
def test_home_assistant_is_as_found(ha):
    """No entity, device or area more than before, and none less - Home Assistant needs a moment to drop
    removed devices."""
    end = time.time() + 30
    while True:
        now = ha.genius_inventory()
        new = {part: sorted(set(now[part]) - set(ha.found[part])) for part in ("entities", "devices", "areas")}
        gone = {part: sorted(set(ha.found[part]) - set(now[part])) for part in ("entities", "devices", "areas")}
        if not (any(new.values()) or any(gone.values())) or time.time() >= end:
            break
        time.sleep(3)
    named = dict(new, areas=[now["areas"][a] for a in new["areas"]])
    assert not any(new.values()), "left in Home Assistant: %s" % named
    assert not any(gone.values()), "missing in Home Assistant: %s" % dict(gone, areas=[ha.found["areas"][a] for a in gone["areas"]])
