"""The radio switched off in the web interface: a red banner on every page with the time that is left, the
indicator in the top bar, switching on again from the banner, and the card on the radio page that switches
it off. Nothing is transmitted.
"""
import re
import time

import pytest

pytestmark = pytest.mark.ui

RADIO, STATUS = "/rest/cc1101/radio", "/rest/cc1101/status"
ON = {"state": "ok", "mode": "rx", "configured": True, "offRemaining": 0}
BANNER, REMAINING = "[data-radio-off]", "[data-radio-off] [data-radio-off-remaining]"
CARD = "[data-radio-off-card]"
INDICATOR = "a[aria-label='Radio status and configuration']"
HEADER = "a[aria-label='Go to overview'], a[aria-label='Go to smoke detector configuration']"
PAGES = ["/", "/gateway/smoke-detectors", "/gateway/alarm-lines", "/gateway/packet-visualizer", "/system/status"]


def seconds(text):
    parts = [int(p) for p in text.strip().split(":")]
    return parts[0] * 3600 + parts[1] * 60 + parts[2] if len(parts) == 3 else parts[0] * 60 + parts[1]


def tip(page):
    return page.locator(INDICATOR).first.evaluate("e => (e.closest('[data-tip]') || {dataset: {}}).dataset.tip")


@pytest.fixture(autouse=True)
def radio_on_afterwards(dev_gg):
    assert dev_gg.get(STATUS) == ON
    yield
    dev_gg.post(RADIO, {"on": True})


def test_no_banner_while_the_radio_listens(webui, admin):
    webui.goto(admin, "/", HEADER)
    assert admin.locator(BANNER).count() == 0
    assert tip(admin) == "Radio listening (RX)"


def test_banner_appears_at_once_on_an_open_page(webui, admin, dev_gg):
    webui.goto(admin, "/", HEADER)
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    banner = admin.locator(BANNER)
    banner.wait_for(state="visible", timeout=5000)
    text = banner.inner_text()
    assert "Radio off" in text and "no alarms are received, nothing is sent" in text
    assert 590 <= seconds(admin.locator(REMAINING).inner_text()) <= 600
    assert tip(admin) == "Radio switched off"
    background = banner.evaluate("e => getComputedStyle(e).backgroundColor")
    error = admin.evaluate("""() => { const p = document.createElement('div'); p.className = 'bg-error';
        document.body.appendChild(p); const c = getComputedStyle(p).backgroundColor; p.remove(); return c; }""")
    assert background == error, "the banner has the error colour"


def test_time_counts_down(webui, admin, dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    admin.locator(BANNER).wait_for(state="visible", timeout=5000)
    first = seconds(admin.locator(REMAINING).inner_text())
    admin.wait_for_timeout(4000)
    second = seconds(admin.locator(REMAINING).inner_text())
    assert 3 <= first - second <= 6
    left = dev_gg.get(STATUS)["offRemaining"]
    assert abs(left - second) <= 2, "what the page shows is what the gateway has left"


@pytest.mark.parametrize("path", PAGES)
def test_banner_is_on_every_page(webui, admin, dev_gg, path):
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    webui.goto(admin, path, BANNER, settle=1500)
    banner = admin.locator(BANNER)
    assert banner.is_visible()
    assert re.fullmatch(r"\d\d:\d\d", admin.locator(REMAINING).inner_text().strip())
    box, bar = banner.bounding_box(), admin.locator(".navbar").first.bounding_box()
    assert abs(box["y"] - (bar["y"] + bar["height"])) <= 1, "right below the top bar"


def test_banner_stays_on_top_when_the_page_is_scrolled(webui, admin, dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    size = admin.viewport_size
    admin.set_viewport_size({"width": size["width"], "height": 500})  # short enough to scroll
    try:
        webui.goto(admin, "/system/status", BANNER, settle=1500)
        admin.evaluate("window.scrollTo(0, 600)")
        admin.wait_for_timeout(500)
        assert admin.evaluate("window.scrollY") > 0, "the page was scrolled"
        box, bar = admin.locator(BANNER).bounding_box(), admin.locator(".navbar").first.bounding_box()
        assert bar["y"] == 0 and abs(box["y"] - bar["height"]) <= 1, "top bar and banner stay on top"
    finally:
        admin.set_viewport_size(size)


def test_time_from_an_hour_on_shows_hours(webui, admin, dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 7200})
    webui.goto(admin, "/", BANNER, settle=1500)
    # right after switching off the banner may still read 2:00:00 - the status the gateway announces sets
    # the countdown once more
    end = time.time() + 8
    while time.time() < end and not re.fullmatch(r"1:59:\d\d", admin.locator(REMAINING).inner_text().strip()):
        admin.wait_for_timeout(250)
    assert re.fullmatch(r"1:59:\d\d", admin.locator(REMAINING).inner_text().strip())


def test_administrator_switches_on_from_the_banner(webui, admin, dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    webui.goto(admin, "/", BANNER, settle=1500)
    admin.locator(BANNER).get_by_role("button", name="Switch On").click()
    admin.locator(BANNER).wait_for(state="detached", timeout=5000)
    assert dev_gg.get(STATUS) == ON
    assert tip(admin) == "Radio listening (RX)"


def test_guest_sees_the_banner_but_cannot_switch(webui, guest, dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    webui.goto(guest, "/", BANNER, settle=1500)
    banner = guest.locator(BANNER)
    assert banner.is_visible() and "Radio off" in banner.inner_text()
    assert banner.get_by_role("button").count() == 0
    dev_gg.post(RADIO, {"on": True})
    banner.wait_for(state="detached", timeout=5000)


def test_banner_goes_when_the_time_is_up(webui, admin, dev_gg):
    webui.goto(admin, "/", HEADER)
    dev_gg.post(RADIO, {"on": False, "seconds": 10})
    admin.locator(BANNER).wait_for(state="visible", timeout=5000)
    admin.locator(BANNER).wait_for(state="detached", timeout=15000)
    assert dev_gg.get(STATUS) == ON


def test_banner_fits_a_phone(webui, admin_credentials, dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    phone = webui.sign_in(*admin_credentials, width=390, height=844)
    phone.locator(BANNER).wait_for(state="visible", timeout=5000)
    assert phone.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "no sideways scrolling"
    box = phone.locator(BANNER).bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 390
    assert phone.locator(BANNER).get_by_role("button", name="Switch On").is_visible()
    assert box["height"] <= 130, "it does not take the screen"


# -- the card on the radio page ------------------------------------------------------------------------------


def test_card_offers_the_times(webui, admin):
    webui.goto(admin, "/system/cc1101", CARD)
    card = admin.locator(CARD)
    assert card.locator("select#radio-off-duration option").all_inner_texts() == \
        ["15 minutes", "30 minutes", "1 hour", "2 hours", "4 hours"]
    assert card.locator("select#radio-off-duration").input_value() == "1800", "30 minutes are preselected"
    assert card.get_by_role("button", name="Switch Radio Off").is_enabled()


def test_switching_off_asks_first_and_abort_changes_nothing(webui, admin, dev_gg):
    webui.goto(admin, "/system/cc1101", CARD)
    admin.locator(CARD).get_by_role("button", name="Switch Radio Off").click()
    dialog = admin.get_by_role("dialog")
    dialog.wait_for(state="visible", timeout=3000)
    assert "For 30 minutes the gateway receives no alarms" in dialog.inner_text()
    dialog.get_by_role("button", name="Abort").click()
    admin.wait_for_timeout(800)
    assert dev_gg.get(STATUS) == ON
    assert admin.locator(BANNER).count() == 0


def test_switching_off_and_on_again_on_the_radio_page(webui, admin, dev_gg):
    webui.goto(admin, "/system/cc1101", CARD)
    card = admin.locator(CARD)
    card.locator("select#radio-off-duration").select_option("900")
    card.get_by_role("button", name="Switch Radio Off").click()
    admin.get_by_role("dialog").get_by_role("button", name="Switch Off").click()
    admin.locator(BANNER).wait_for(state="visible", timeout=5000)
    now = dev_gg.get(STATUS)
    assert now["mode"] == "off" and 890 <= now["offRemaining"] <= 900
    assert "The radio is off. On again in" in card.inner_text()
    assert card.locator("select#radio-off-duration").count() == 0, "no second switch-off while it is off"
    card.get_by_role("button", name="Switch Radio On").click()
    admin.locator(BANNER).wait_for(state="detached", timeout=5000)
    assert dev_gg.get(STATUS) == ON
    assert card.get_by_role("button", name="Switch Radio Off").is_visible()


def test_no_page_errors(webui):
    assert webui.errors == []


def test_what_the_card_is_for_is_behind_the_icon_in_its_title(webui, admin):
    """The card has the control; the explanation opens from the icon next to its title."""
    webui.goto(admin, "/system/cc1101", CARD)
    about = "The radio comes back by itself when the time is up"
    assert admin.get_by_text(about).count() == 0
    admin.locator("button[aria-label='About switching the radio off']").click()
    assert admin.get_by_text(about).is_visible()
    admin.keyboard.press("Escape")
    assert admin.get_by_text(about).count() == 0
