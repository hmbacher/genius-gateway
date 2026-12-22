"""The MQTT settings changed in the web interface, and put back: a broker that does not answer, another client
ID. The settings hold the broker password, so the suite never reads them over REST - it types into the form
of the page, and what it reads there to put back (the host of the broker) is never printed.
"""
import time

import pytest

from bench.env import Secret

pytestmark = [pytest.mark.ui, pytest.mark.slow]

UNREACHABLE = "192.0.2.1"  # TEST-NET-1: nobody answers there
HOST = "#mqtt-uri"  # the address is three fields: protocol, host (this one) and port
CLIENT_ID = "gg-regression-client"
EXPAND = ("xpath=//span[normalize-space()='General Settings']/ancestor::*[.//button[contains(@class,"
          "'btn-circle')]][1]//button[contains(@class,'btn-circle')]")


def status(dev_gg):
    return dev_gg.get("/rest/mqttStatus")


def wait(condition, timeout=60):
    end = time.time() + timeout
    while True:
        result = condition()
        if result or time.time() > end:
            return result
        time.sleep(1)


def form(webui, page):
    """The form of the general MQTT settings, loaded and open."""
    webui.goto(page, "/connections/mqtt", "text=General Settings")
    uri = page.locator(HOST)
    if uri.count() == 0:  # the card shows its content only when open
        page.locator(EXPAND).first.click()
    uri.wait_for(state="visible", timeout=10000)
    return uri.locator("xpath=ancestor::form")


def apply(page, mqtt_form):
    mqtt_form.get_by_role("button", name="Apply", exact=True).click()
    page.wait_for_timeout(2000)


@pytest.fixture(scope="module")
def settings(webui, admin, dev_gg):
    """What the form holds before the tests - the host of the broker as a Secret - and put back after them."""
    if not status(dev_gg)["connected"]:
        pytest.skip("Dev-GG is not connected to MQTT")
    mqtt_form = form(webui, admin)
    found = {"host": Secret(admin.locator(HOST).input_value()),
             "client_id": admin.locator("#clientid").input_value()}
    del mqtt_form
    yield found
    mqtt_form = form(webui, admin)
    changed = False
    for selector, key in ((HOST, "host"), ("#clientid", "client_id")):
        if admin.locator(selector).input_value() != found[key]:
            admin.locator(selector).fill(found[key])
            changed = True
    if changed:
        apply(admin, mqtt_form)
    assert wait(lambda: status(dev_gg)["connected"], timeout=90), "Dev-GG is connected to its broker again"


def test_status_names_the_connection(dev_gg, settings):
    now = status(dev_gg)
    assert now["enabled"] is True and now["connected"] is True
    assert now["client_id"] == settings["client_id"]


def test_broker_that_does_not_answer(webui, admin, dev_gg, broker, settings):
    status_topic = "genius-gateway/%s/status" % dev_gg.mac_id
    with broker.watch(status_topic) as watch:
        time.sleep(1)
        mqtt_form = form(webui, admin)
        t = time.time()
        admin.locator(HOST).fill(UNREACHABLE)
        apply(admin, mqtt_form)
        assert wait(lambda: not status(dev_gg)["connected"], timeout=30), "the connection is given up"
        assert watch.wait(status_topic, "offline", since=t, timeout=30), "the status topic says offline"
        time.sleep(10)
        now = status(dev_gg)
        assert now["enabled"] is True and now["connected"] is False, "it keeps trying, without success"
        assert dev_gg.get("/rest/systemStatus")["uptime"] > 0, "the gateway goes on working"

        mqtt_form = form(webui, admin)
        assert admin.locator(HOST).input_value() == UNREACHABLE, "the address was stored"
        t = time.time()
        admin.locator(HOST).fill(settings["host"])
        apply(admin, mqtt_form)
        assert wait(lambda: status(dev_gg)["connected"], timeout=90), "connected to its broker again"
        assert watch.wait(status_topic, "online", since=t, timeout=30), "the status topic says online"


def test_another_client_id(webui, admin, dev_gg, settings):
    mqtt_form = form(webui, admin)
    admin.locator("#clientid").fill(CLIENT_ID)
    apply(admin, mqtt_form)
    assert wait(lambda: status(dev_gg)["client_id"] == CLIENT_ID and status(dev_gg)["connected"], timeout=60), \
        "connected again under the new client ID"
    mqtt_form = form(webui, admin)
    admin.locator("#clientid").fill(settings["client_id"])
    apply(admin, mqtt_form)
    assert wait(lambda: status(dev_gg)["client_id"] == settings["client_id"] and status(dev_gg)["connected"],
                timeout=60)


def test_address_that_is_no_address_is_not_applied(webui, admin, dev_gg, settings):
    mqtt_form = form(webui, admin)
    admin.locator(HOST).fill("not a broker address")
    admin.locator("#clientid").click()  # leave the field: it is checked then
    admin.wait_for_timeout(500)
    assert mqtt_form.get_by_role("button", name="Apply", exact=True).is_disabled()
    assert status(dev_gg)["connected"] is True


def test_no_page_errors(webui):
    assert webui.errors == []
