"""The activity log dialog shows the mount events of an old FM Pro: taken off its base, put back.

A made-up smoke detector with an old FM Pro on the made-up line; the frames are sent by the simulator.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.cleanup import remove_test_data
from bench.webui import DIALOG, ROWS, dialog_text

pytestmark = [pytest.mark.ui, pytest.mark.rf]

PRO = 900247
LOCATION = "Regression Mount Log"
MOUNT = 6  # activity log entry type (src/GeniusDeviceStatus.h)


@pytest.fixture(scope="module")
def logged(webui, dev_gg, simulator, ha_or_none):
    dev_gg.put_device(testdata.detector(PRO, LOCATION, radio_model=testdata.RM_FM_PRO))
    time.sleep(2)
    for event, title in ((sim.MOUNT_DISMOUNTED, "taken off"), (sim.MOUNT_MOUNTED, "put back")):
        count = len(mount_entries(dev_gg))
        simulator.send(sim.mount_event(PRO, event), "Regression mount log: " + title)
        end = time.time() + 15
        while len(mount_entries(dev_gg)) <= count and time.time() < end:
            time.sleep(0.3)
    yield
    webui.close()  # no page may reload lists while the test data is deleted
    remove_test_data(dev_gg, ha_or_none, [LOCATION])


def mount_entries(dev_gg):
    return [e for e in dev_gg.device(PRO).get("events", []) if e["type"] == MOUNT]


def test_both_events_are_in_the_log(dev_gg, logged):
    assert [e["mount"] for e in mount_entries(dev_gg)] == [sim.MOUNT_DISMOUNTED, sim.MOUNT_MOUNTED]


def test_activity_log_dialog_names_them(webui, admin, logged):
    webui.goto(admin, "/gateway/smoke-detectors", ROWS)
    row = admin.locator("xpath=//div[contains(@class,'md:grid')][.//div[normalize-space()='%s']]" % LOCATION)
    row.locator("button[aria-label='Show activity log']").click(force=True)
    dialog = admin.locator(DIALOG)
    dialog.wait_for()
    assert "Activity of device %s" % LOCATION in dialog_text(admin)
    texts = dialog.locator("tbody tr").all_inner_texts()
    mounts = [t for t in texts if "its base" in t]
    assert len(mounts) == 2
    assert "Put back on its base" in mounts[0] and "Taken off its base" in mounts[1], "newest first"
    assert all("Reported by its radio module" in t for t in mounts)
    for entry in dialog.locator("tbody tr").filter(has_text="its base").all():
        assert entry.locator("svg").count() >= 1, "with its icon"
    dialog.get_by_role("button", name="Close").first.click()
    dialog.wait_for(state="detached")


def test_no_page_errors(webui):
    assert webui.errors == []
