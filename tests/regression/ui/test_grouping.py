"""Smoke detectors grouped by alarm line, on the overview and in the smoke detector list.

The tests build on each other: first the installation as it is, then with three made-up smoke detectors -
two on made-up alarm lines, one without a line. Two lines of their own, so the grouping does not depend on
the smoke detectors Dev-GG has (it groups by itself only with more than one known line). Nothing is
transmitted.
"""
import time

import pytest

from bench import testdata
from bench.cleanup import remove_test_data
from bench.webui import CARDS, GROUP_TOGGLE, ROWS, group_headings

pytestmark = pytest.mark.ui

ON_LINE, ON_SECOND_LINE, NO_LINE = 900201, 900203, 900202
SECOND_LINE = testdata.TEST_LINE + 1
LOCATIONS = ["Regression Line", "Regression Second Line", "Regression No Line"]
ADDED = 3


def lines_in_use(devices):
    """Alarm lines the detectors are on; a detector without a known line does not count."""
    return {(d.get("radioModule") or {}).get("lineId") or 0 for d in devices} - {0}


@pytest.fixture(scope="module")
def installation(dev_gg):
    """Smoke detectors and alarm lines of Dev-GG before the made-up ones are added."""
    return {"devices": dev_gg.devices(), "names": {line["id"]: line["name"] for line in dev_gg.lines()}}


@pytest.fixture(scope="module")
def more_detectors(webui, dev_gg, ha_or_none, installation):
    dev_gg.put_device(testdata.detector(ON_LINE, LOCATIONS[0], radio_model=testdata.RM_FM_BASIS_X))
    time.sleep(2)
    dev_gg.put_device(testdata.detector(ON_SECOND_LINE, LOCATIONS[1], radio_model=testdata.RM_FM_BASIS_X,
                                        line_id=SECOND_LINE))
    time.sleep(2)
    dev_gg.put_device(testdata.detector(NO_LINE, LOCATIONS[2], radio_model=testdata.RM_FM_BASIS_X, line_id=0))
    time.sleep(6)
    yield
    webui.close()  # no page may reload lists while the test data is deleted
    remove_test_data(dev_gg, ha_or_none, LOCATIONS)


def test_one_alarm_line_is_not_grouped(webui, admin, installation):
    devices = installation["devices"]
    if len(lines_in_use(devices)) > 1:
        pytest.skip("the smoke detectors of Dev-GG are on more than one alarm line")

    assert group_headings(admin) == []
    assert admin.locator(CARDS).count() == len(devices)

    webui.goto(admin, "/gateway/smoke-detectors",
               "button[aria-label='Show activity log'], p:has-text('No smoke detectors configured yet')")
    assert group_headings(admin) == []
    assert admin.locator(GROUP_TOGGLE).count() == 0, "no toggle while there is nothing to group"
    assert admin.locator(ROWS).count() == len(devices)


def expected_groups(installation):
    """line ID -> (start of the heading, number of detectors), with the made-up detectors added."""
    groups = {}
    for d in installation["devices"]:
        key = (d.get("radioModule") or {}).get("lineId") or 0
        groups[key] = groups.get(key, 0) + 1
    for key in (testdata.TEST_LINE, SECOND_LINE):
        groups[key] = groups.get(key, 0) + 1
    groups[0] = groups.get(0, 0) + 1
    names = installation["names"]
    return {key: ("Alarm line unknown" if key == 0 else names.get(key) or "Line %d" % key, count)
            for key, count in groups.items()}


def assert_grouped(headings, installation):
    expected = expected_groups(installation)
    assert sorted(h["key"] for h in headings) == sorted(expected)
    assert headings[-1]["key"] == 0, "the detectors without a known line come last"
    for h in headings:
        name, count = expected[h["key"]]
        assert h["text"].startswith(name), h
        assert ("%d detector" % count) + ("" if count == 1 else "s") in h["text"], h


def test_overview_groups_by_itself_with_a_second_line(webui, admin, installation, more_detectors):
    webui.goto(admin, "/", CARDS)
    headings = group_headings(admin)
    assert_grouped(headings, installation)
    unlisted = next(h for h in headings if h["key"] == testdata.TEST_LINE)
    assert unlisted["text"].startswith("Line %d" % testdata.TEST_LINE), "a line the gateway does not list"


def test_list_is_grouped_and_groups_fold(webui, admin, installation, more_detectors):
    total = len(installation["devices"]) + ADDED
    webui.goto(admin, "/gateway/smoke-detectors", "button[aria-label='Show activity log']")
    assert_grouped(group_headings(admin), installation)
    assert admin.locator(ROWS).count() == total
    assert admin.locator(GROUP_TOGGLE).get_attribute("aria-pressed") == "true"

    heading = admin.locator("button[data-line='%d']" % testdata.TEST_LINE)
    heading.click()
    admin.wait_for_timeout(500)
    assert heading.get_attribute("aria-expanded") == "false"
    assert admin.locator(ROWS).count() == total - 1, "the folded group hides its detector"
    heading.click()
    admin.wait_for_timeout(500)
    assert admin.locator(ROWS).count() == total


def test_grouping_can_be_switched_off(admin, installation, more_detectors):
    total = len(installation["devices"]) + ADDED
    admin.locator(GROUP_TOGGLE).click()
    admin.wait_for_timeout(500)
    assert group_headings(admin) == []
    assert admin.locator(ROWS).count() == total

    admin.locator(GROUP_TOGGLE).click()
    admin.wait_for_timeout(500)
    assert len(group_headings(admin)) == len(expected_groups(installation))


def test_non_admin_user_sees_the_groups(guest, installation, more_detectors):
    assert_grouped(group_headings(guest), installation)


def test_no_page_errors(webui):
    assert webui.errors == []
