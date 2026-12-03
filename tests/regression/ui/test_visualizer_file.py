"""Packet Visualizer without the radio: a packets log loaded from a file, the settings that show or hide
details and meta data, copy, save and clear.

The file holds frames of made-up detectors (built like the simulator builds them - nothing is sent). The
WebSocket Logger is switched off meanwhile, so no packet from the air joins the log; settings are put back.
"""
import json
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.cleanup import remove_test_data
from bench.webui import DIALOG

pytestmark = pytest.mark.ui

A, B = 900292, 900293
LOCATIONS = {A: "Regression File A", B: "Regression File B"}
LOGGER, VISUALIZER = "/rest/wslogger", "/rest/packet-visualizer"
PAGE = "/gateway/packet-visualizer"
PACKET = "div.genius-packet"
FRAMES = [sim.status_change(A, set_mask=sim.BATTERY_LOW), sim.supervision_series(sim.module_of(B))]

# The text of every copy, as the page copies it (over http without navigator.clipboard)
CATCH_COPY = """document.addEventListener('copy', () => {
    const el = document.activeElement;
    window.__copied = el && 'value' in el ? el.value : String(document.getSelection());
}, true);"""


def packets_file(path):
    now = int(time.time() * 1000)
    packets = [{"id": i + 1, "timestampFirst": now, "timestampLast": now, "type": None,
                "data": {"__type": "Uint8Array", "data": list(frame)}, "counter": 1, "hash": 0,
                "generalInfo": None, "specificInfo": None} for i, frame in enumerate(FRAMES)]
    path.write_text(json.dumps(packets), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def page(webui, admin, dev_gg, ha_or_none, tmp_path_factory):
    found_logger, found_viz = dev_gg.get(LOGGER), dev_gg.get(VISUALIZER)
    dev_gg.post(LOGGER, dict(found_logger, wsLoggerEnabled=False))
    dev_gg.post(VISUALIZER, dict(found_viz, showDetails=True, showMetadata=True))
    for device_id in (A, B):
        dev_gg.put_device(testdata.detector(device_id, LOCATIONS[device_id], testdata.RM_FM_PRO_X))
        time.sleep(1)
    admin.add_init_script(CATCH_COPY)
    webui.goto(admin, PAGE, "[data-testid=logger-disabled]")
    admin.locator("input#upload").set_input_files(str(packets_file(tmp_path_factory.mktemp("viz") / "log.json")))
    confirm = admin.locator(DIALOG, has_text="Re-analyze packets?")
    confirm.wait_for()
    confirm.get_by_role("button", name="Yes").click()
    confirm.wait_for(state="detached")
    admin.wait_for_timeout(500)
    yield admin
    webui.close()
    dev_gg.post(VISUALIZER, found_viz)
    dev_gg.post(LOGGER, found_logger)
    remove_test_data(dev_gg, ha_or_none, list(LOCATIONS.values()))


def texts(page):
    return [" ".join(t.split()) for t in page.locator(PACKET).all_text_contents()]


def toggle(page, label):
    return page.locator("label", has_text=label).locator("input[type=checkbox]")


def test_loaded_packets_are_analyzed(page):
    shown = texts(page)
    assert len(shown) == 2
    assert "Status Change" in shown[0] and LOCATIONS[A] in shown[0] and "36 B" in shown[0]
    assert "Supervision Series" in shown[1] and LOCATIONS[B] in shown[1] and "28 B" in shown[1]


def test_meta_data_can_be_hidden(page, dev_gg):
    assert page.locator(PACKET + " .meta-row-outer").count() == 2
    toggle(page, "Show meta data of packets").uncheck()
    page.wait_for_timeout(1000)
    assert dev_gg.get(VISUALIZER)["showMetadata"] is False, "stored"
    assert page.locator(PACKET + " .meta-row-outer").count() == 0
    assert all(not t.startswith("#") for t in texts(page)), "no packet number"
    toggle(page, "Show meta data of packets").check()
    page.wait_for_timeout(1000)
    assert dev_gg.get(VISUALIZER)["showMetadata"] is True
    assert page.locator(PACKET + " .meta-row-outer").count() == 2


def test_details_can_be_hidden(page, dev_gg):
    assert "Status Change" in texts(page)[0]
    toggle(page, "Show packet details").uncheck()
    page.wait_for_timeout(1000)
    assert dev_gg.get(VISUALIZER)["showDetails"] is False, "stored"
    shown = texts(page)
    assert all("Status Change" not in t and "Supervision Series" not in t for t in shown), "no interpretation"
    assert all(LOCATIONS[A] not in t for t in shown)
    toggle(page, "Show packet details").check()
    page.wait_for_timeout(1000)
    assert dev_gg.get(VISUALIZER)["showDetails"] is True
    assert "Status Change" in texts(page)[0]


def test_settings_are_kept_for_the_next_visit(page, webui, dev_gg):
    dev_gg.post(VISUALIZER, {"showDetails": False, "showMetadata": True})
    try:
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("[data-testid=logger-disabled]")
        page.wait_for_timeout(1500)
        assert toggle(page, "Show packet details").is_checked() is False
        assert toggle(page, "Show meta data of packets").is_checked() is True
    finally:
        dev_gg.post(VISUALIZER, {"showDetails": True, "showMetadata": True})


def load_again(page, tmp_path_factory):
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("[data-testid=logger-disabled]")
    page.locator("input#upload").set_input_files(str(packets_file(tmp_path_factory.mktemp("viz") / "log.json")))
    confirm = page.locator(DIALOG, has_text="Re-analyze packets?")
    confirm.wait_for()
    confirm.get_by_role("button", name="Yes").click()
    confirm.wait_for(state="detached")
    page.wait_for_timeout(500)


def test_copy_works_over_http(page, tmp_path_factory):
    """navigator.clipboard exists in secure contexts only - up to v1.6.2 the button did nothing over http."""
    load_again(page, tmp_path_factory)
    page.locator("[data-tip='Copy packet data to clipboard'] button").click()
    page.wait_for_function("() => window.__copied !== undefined", timeout=5000)
    copied = json.loads(page.evaluate("() => window.__copied"))
    assert [p["data"]["data"] for p in copied] == [list(f) for f in FRAMES], "the format of a saved file"
    assert page.get_by_text("Packets log copied to clipboard.").count() == 1


def test_save_writes_the_log(page, tmp_path_factory):
    with page.expect_download() as download:
        page.locator("[data-tip='Save packets log to file'] button").click()
    path = tmp_path_factory.mktemp("viz") / "saved.json"
    download.value.save_as(path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert [p["data"]["data"] for p in saved] == [list(f) for f in FRAMES]
    assert [p["type"]["name"] for p in saved] == ["Status Change", "Supervision Series"], "analyzed"


def test_clear_asks_first(page):
    page.locator("[data-tip='Clear packets log'] button").click()
    confirm = page.locator(DIALOG, has_text="Are you sure you want to clear the packet logs?")
    confirm.wait_for()
    confirm.get_by_role("button", name="Abort").click()
    confirm.wait_for(state="detached")
    assert page.locator(PACKET).count() == 2
    page.locator("[data-tip='Clear packets log'] button").click()
    confirm.wait_for()
    confirm.get_by_role("button", name="Clear").click()
    confirm.wait_for(state="detached")
    assert page.locator(PACKET).count() == 0
    for tip in ("Copy packet data to clipboard", "Clear packets log", "Save packets log to file"):
        assert page.locator("[data-tip='%s'] button" % tip).is_disabled(), tip


def test_no_page_errors(webui):
    assert webui.errors == []
