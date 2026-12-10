"""Packet Visualizer and WebSocket Logger page open at the same time, plus a logging tool.

- all three get a connection (two browser tabs once used up the web server's connections)
- logger switched off: the visualizer says so
- logger switched on again: the visualizer connects again by itself
Nothing is transmitted - the packet counters are covered by the radio tests.
"""
import time

import pytest

from bench.logger import connect_logger

pytestmark = pytest.mark.ui

CLIENTS = "/rest/wslogger/clients"
SETTINGS = "/rest/wslogger"
VISUALIZER = "packet-visualizer"


def names(dev_gg):
    return [c.get("name") for c in dev_gg.get(CLIENTS)["clients"]]


def wait_for(condition, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.5)
    return False


@pytest.fixture(scope="module")
def logger_on(dev_gg):
    was_enabled = dev_gg.get(SETTINGS).get("wsLoggerEnabled")
    dev_gg.post(SETTINGS, {"wsLoggerEnabled": True})
    yield
    dev_gg.post(SETTINGS, {"wsLoggerEnabled": bool(was_enabled)})


@pytest.fixture(scope="module")
def visualizer(webui, admin, logger_on):
    """Two tabs of one browser session: the WebSocket Logger page and the Packet Visualizer."""
    page = admin.context.new_page()
    page.goto(webui.base + "/gateway/packet-visualizer", wait_until="domcontentloaded")
    webui.goto(admin, "/gateway/wslogger", "text=WebSocket Logger")
    return page


def test_visualizer_is_listed_with_two_tabs_open(dev_gg, visualizer):
    assert wait_for(lambda: VISUALIZER in names(dev_gg), 20), names(dev_gg)


def test_visualizer_connects_as_the_signed_in_user(dev_gg, visualizer, admin_credentials):
    """The logger admits no client without a token: the visualizer sends the one of its user."""
    assert wait_for(lambda: VISUALIZER in names(dev_gg), 20), names(dev_gg)
    listed = next(c for c in dev_gg.get(CLIENTS)["clients"] if c.get("name") == VISUALIZER)
    assert listed.get("user") == admin_credentials[0]
    assert "loggerToken" not in listed


def test_a_third_client_connects_at_once(dev_gg, visualizer):
    started = time.time()
    tool = connect_logger(dev_gg, "?client=regression-tool")
    try:
        tool.recv()
        assert time.time() - started < 5
        assert wait_for(lambda: "regression-tool" in names(dev_gg), 5)
    finally:
        tool.close()


def test_visualizer_says_when_the_logger_is_off(dev_gg, visualizer):
    dev_gg.post(SETTINGS, {"wsLoggerEnabled": False})
    assert wait_for(lambda: visualizer.locator("[data-testid=logger-disabled]").count() > 0, 25)
    assert names(dev_gg) == []


def test_visualizer_reconnects_by_itself(dev_gg, visualizer):
    dev_gg.post(SETTINGS, {"wsLoggerEnabled": True})
    # a disabled logger is checked again every 10 s
    assert wait_for(lambda: VISUALIZER in names(dev_gg), 45), names(dev_gg)
    assert wait_for(lambda: visualizer.locator("text=Waiting for packets").count() > 0, 10)


def test_no_page_errors(webui):
    assert webui.errors == []
