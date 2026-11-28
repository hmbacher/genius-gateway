"""Runs last: the bench is in the state the run found it in."""
import time

import pytest

from bench import testdata
from bench.snapshot import differences, gateway_configuration

pytestmark = pytest.mark.bench


def test_no_made_up_detectors_or_lines_on_dev_gg(dev_gg):
    assert [d["id"] for d in dev_gg.devices() if testdata.is_test_device(d["id"])] == []
    assert [line["id"] for line in dev_gg.lines() if testdata.is_test_line(line["id"])] == []


def test_dev_gg_configuration_is_as_found(dev_gg):
    assert differences(dev_gg.found, gateway_configuration(dev_gg)) == []


def test_nothing_of_the_suite_is_retained_on_the_broker(broker):
    assert broker.retained("gg-test/#") == {}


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
