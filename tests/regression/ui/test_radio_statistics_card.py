"""The card "Reception" on the radio page: the counters of GET /rest/cc1101/statistics, for administrators,
refreshed while the page is open. Nothing is transmitted."""
import re

import pytest

pytestmark = pytest.mark.ui

STATISTICS = "/rest/cc1101/statistics"
CARD = "[data-radio-statistics]"
ROWS = ["packets", "repetitions", "checksumErrors", "fifoOverflows", "receiverRestarts", "notHandled", "notLogged"]


def shown(page, name):
    text = page.locator("%s [data-statistic='%s'] [data-statistic-value]" % (CARD, name)).inner_text()
    return int(text.strip().replace(",", ""))


def test_card_shows_every_counter(webui, admin, dev_gg):
    before = dev_gg.get(STATISTICS)
    webui.goto(admin, "/system/cc1101", CARD + " [data-statistic]")
    after_page = {name: shown(admin, name) for name in ROWS}
    after = dev_gg.get(STATISTICS)
    for name in ROWS:
        assert before[name] <= after_page[name] <= after[name], name
    assert admin.locator(CARD + " [data-statistic]").count() == len(ROWS)
    assert admin.locator(CARD + " [data-statistics-failed]").count() == 0


def test_card_says_since_when_it_counts(webui, admin):
    webui.goto(admin, "/system/cc1101", CARD + " [data-statistics-since]")
    text = admin.locator(CARD + " [data-statistics-since]").inner_text()
    assert re.search(r"Counted for \d+ (s|min|h|d)", text), text
    assert "since the start of the gateway" in text


def test_card_is_refreshed_while_the_page_is_open(webui, admin, dev_gg):
    webui.goto(admin, "/system/cc1101", CARD + " [data-statistics-since]")
    with admin.expect_response(lambda r: r.url.endswith(STATISTICS) and r.status == 200, timeout=12000):
        pass  # the page asks again by itself, every five seconds


def test_guest_does_not_get_the_radio_page(webui, guest):
    guest.goto(webui.base + "/system/cc1101", wait_until="domcontentloaded")
    guest.wait_for_timeout(1500)
    assert guest.locator(CARD).count() == 0


def test_explanations_are_behind_info_icons(webui, admin):
    """The card shows the counters; what a counter means opens from the icon next to it, and closes again."""
    webui.goto(admin, "/system/cc1101", CARD + " [data-statistic]")
    note = "Read from the radio chip with a correct checksum."
    assert admin.get_by_text(note).count() == 0
    admin.locator("button[aria-label='About: Packets received']").click()
    assert admin.get_by_text(note).is_visible()
    admin.keyboard.press("Escape")
    assert admin.get_by_text(note).count() == 0
    assert admin.locator(CARD + " button[aria-label^='About: ']").count() == len(ROWS)


def test_what_the_card_is_about_is_behind_the_icon_in_its_title(webui, admin):
    webui.goto(admin, "/system/cc1101", CARD + " [data-statistic]")
    about = "What the gateway counted while receiving, since its start."
    assert admin.get_by_text(about).count() == 0
    admin.locator("button[aria-label='About the reception counters']").click()
    assert admin.get_by_text(about).is_visible()
    admin.keyboard.press("Escape")


def test_last_explanation_is_not_cut_off_by_the_card(webui, admin):
    """It opens below its icon, in the last row beyond the lower edge of the card."""
    webui.goto(admin, "/system/cc1101", CARD + " [data-statistic]")
    admin.locator("button[aria-label='About: Packets not sent to logger clients']").click()
    popover = admin.get_by_text("A client of the WebSocket logger did not take the packets as fast as they came.")
    box = popover.bounding_box()
    assert box and box["height"] > 10
    middle = admin.evaluate("([x, y]) => { const e = document.elementFromPoint(x, y); return e ? e.innerText : ''; }",
                            [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2])
    assert "A client of the WebSocket logger" in middle, "something lies over the explanation, or it is cut off"
    admin.keyboard.press("Escape")
