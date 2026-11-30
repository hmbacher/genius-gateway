"""Packet Visualizer: copies of a frame are shown once and counted, a different frame gets its own entry, and so
does the same frame again after another one. No radio: the WebSocket logger is played by the test (Playwright
route_web_socket), in the format the gateway sends - a cc1101_packet_t. The logger setting is answered by the
test as well, so Dev-GG's settings stay as they are.
"""
import json
import struct

import pytest

from bench import simulator as sim

pytestmark = pytest.mark.ui

PACKET = "div.genius-packet"
A, B = sim.status_change(900293, set_mask=sim.DEVICE_FAULT), sim.supervision_series(sim.module_of(900293))


def logger_packet(frame, t_ms, rssi=0x40):
    """cc1101_packet_t: uint64 timestamp, the RX FIFO (length byte, frame, status bytes), data pointer, length."""
    fifo = bytes([len(frame)]) + frame + bytes([rssi, 0x80])
    return struct.pack("<Q", t_ms) + fifo + bytes(64 - len(fifo)) + struct.pack("<II", 0x3FC00009, len(frame))


@pytest.fixture(scope="module")
def logger(webui, admin):
    routes = []
    admin.route("**/rest/wslogger", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps({"wsLoggerEnabled": True})))
    admin.route_web_socket("**/ws/logger*", lambda ws: routes.append(ws))
    webui.goto(admin, "/gateway/packet-visualizer", "text=Waiting for packets")
    admin.wait_for_timeout(1000)
    assert routes, "the page connected to the logger"
    t = [1000]

    def send(frame, copies=1, rssi=0x40):
        for _ in range(copies):
            t[0] += 115
            routes[-1].send(logger_packet(frame, t[0], rssi))
            admin.wait_for_timeout(60)
        admin.wait_for_timeout(400)

    yield send
    admin.unroute("**/rest/wslogger")


def entries(page):
    """(counter, type) of every packet shown."""
    shown = []
    for element in page.locator(PACKET).all():
        chips = [c.strip() for c in element.locator(".meta-data").all_text_contents()]
        counter = next(int(c[:-1]) for c in chips if c.endswith("×"))
        text = " ".join(element.inner_text().split())
        shown.append((counter, "Status Change" if "Status Change" in text else
                      "Supervision Series" if "Supervision Series" in text else text[:30]))
    return shown


def test_copies_are_counted_on_one_entry(admin, logger):
    logger(A, copies=5)
    assert entries(admin) == [(5, "Status Change")]


def test_signal_strength_is_no_reason_for_a_new_entry(admin, logger):
    """The copies differ in the status bytes the radio appends (signal strength) - not in the frame."""
    logger(A, copies=2, rssi=0x10)
    assert entries(admin) == [(7, "Status Change")]


def test_another_frame_gets_its_own_entry(admin, logger):
    logger(B, copies=3)
    assert entries(admin) == [(7, "Status Change"), (3, "Supervision Series")]


def test_the_same_frame_after_another_is_a_new_entry(admin, logger):
    logger(A)
    assert entries(admin) == [(7, "Status Change"), (3, "Supervision Series"), (1, "Status Change")]


def test_no_page_errors(webui):
    assert webui.errors == []
