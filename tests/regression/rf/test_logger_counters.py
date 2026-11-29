"""WebSocket logger: what a client receives is what the gateway counts for it - for a logging tool and for
the Packet Visualizer, which also shows the packet."""
import threading
import time

import pytest
import websocket
from playwright.sync_api import sync_playwright

from bench import simulator as sim
from bench.webui import WebUi
from conftest import wait_for

SETTINGS, CLIENTS = "/rest/wslogger", "/rest/wslogger/clients"
REPEAT = 10


@pytest.fixture(scope="module")
def logger_on(dev_gg):
    found = dev_gg.get(SETTINGS)
    dev_gg.post(SETTINGS, {"wsLoggerEnabled": True})
    yield
    dev_gg.post(SETTINGS, found)


def client(dev_gg, name):
    return next((c for c in dev_gg.get(CLIENTS)["clients"] if c.get("name") == name), None)


@pytest.fixture(scope="module")
def clients(dev_gg, admin_credentials, logger_on):
    """A logging tool that counts the binary messages it gets, and the Packet Visualizer in a browser."""
    received = {"packets": 0}
    tool = websocket.create_connection(dev_gg.ws_base + "/ws/logger?client=regression-recorder", timeout=5)
    tool.recv()
    tool.settimeout(None)

    def read():
        while True:
            try:
                opcode, _ = tool.recv_data()
            except Exception:  # noqa: BLE001 - the connection is closed at the end
                return
            if opcode == websocket.ABNF.OPCODE_BINARY:
                received["packets"] += 1

    threading.Thread(target=read, daemon=True).start()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ui = WebUi(browser, dev_gg.base)
        page = ui.sign_in(*admin_credentials)
        page.goto(ui.base + "/gateway/packet-visualizer", wait_until="domcontentloaded")
        assert wait_for(lambda: client(dev_gg, "packet-visualizer"), timeout=20), "the visualizer is connected"
        yield {"received": received, "page": page, "ui": ui}
        ui.close()
        browser.close()
    tool.close()


def test_every_packet_is_counted(dev_gg, simulator, clients):
    clients["received"]["packets"] = 0
    simulator.send(sim.supervision_series(sim.module_of(900201)), "Supervision series (logger counters)",
                   repeat=REPEAT, settle=8)
    tool, visualizer = client(dev_gg, "regression-recorder"), client(dev_gg, "packet-visualizer")
    received = clients["received"]["packets"]
    assert received > 0, "the tool received packets"
    assert tool["packets"] == received, "the gateway counted what the tool received"
    assert visualizer["packets"] == received, "and the same for the visualizer"
    assert tool["bytes"] > 0


def test_visualizer_shows_the_packet(clients):
    page = clients["page"]
    assert wait_for(lambda: "Supervision Series" in page.evaluate("() => document.body.innerText"), timeout=10)


def test_no_page_errors(clients):
    assert clients["ui"].errors == []
