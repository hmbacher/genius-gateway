"""The notice about smoke detectors whose stored data could not be read at the start of the gateway.

Every smoke detector has a file of its own; one that cannot be read costs that detector, and administrators
are told in a dialog until one of them confirms it. Here the answer of the gateway is made up in the browser
(nothing is damaged on Dev-GG - that is done in upgrade/test_file_per_detector.py): what the dialog shows,
who gets to see it, and what the confirmation sends.
"""
import pytest

pytestmark = pytest.mark.ui

DIALOG = "[role=dialog]"
ONE = [{"id": 900241, "label": "Regression Kitchen (smoke detector 80900241)"}]
TWO = ONE + [{"id": 900242, "label": "Regression Hall (smoke detector 80900242)"}]
MARKUP = [{"id": 900243, "label": "<img src=x onerror=window.broken=1> & Cellar (smoke detector 80900243)"}]


def with_lost(page, devices):
    """Reload the page with this answer to the question for lost detectors. Returns what the page sent:
    {"asked": n, "acknowledged": n}."""
    sent = {"asked": 0, "acknowledged": 0}

    def unreadable(route):
        sent["asked"] += 1
        route.fulfill(json={"devices": devices})

    def acknowledge(route):
        sent["acknowledged"] += 1
        route.fulfill(json={"success": True})

    page.unroute_all()
    page.route("**/rest/gateway-devices/unreadable", unreadable)
    page.route("**/rest/gateway-devices/unreadable/acknowledge", acknowledge)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("[data-condition], .alert:has-text('No Genius devices set up yet')", timeout=60000)
    page.wait_for_timeout(2500)
    return sent


def test_no_dialog_while_nothing_is_lost(admin):
    """The answer of Dev-GG itself: an empty list."""
    assert admin.locator(DIALOG).count() == 0


def test_administrator_is_told_about_a_lost_detector(admin):
    sent = with_lost(admin, ONE)
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=5000)
    text = " ".join(dialog.inner_text().split())
    assert "Smoke detector lost" in text
    assert "could not read the stored data of this smoke detector" in text
    assert ONE[0]["label"] in text
    assert "no longer in the list of smoke detectors" in text and "import a backup" in text
    assert sent == {"asked": 1, "acknowledged": 0}, "nothing is confirmed by showing it"


def test_confirming_tells_the_gateway(admin):
    sent = with_lost(admin, ONE)
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=5000)
    dialog.get_by_role("button", name="Dismiss").click()
    dialog.wait_for(state="detached", timeout=5000)
    admin.wait_for_timeout(500)
    assert sent["acknowledged"] == 1


def test_several_lost_detectors_are_listed(admin):
    with_lost(admin, TWO)
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=5000)
    text = " ".join(dialog.inner_text().split())
    assert "Smoke detectors lost" in text and "these 2 smoke detectors" in text
    assert dialog.locator("li").all_inner_texts() == [d["label"] for d in TWO]
    dialog.get_by_role("button", name="Dismiss").click()


def test_location_is_shown_as_text_not_as_markup(admin):
    """The label holds what a user typed as location."""
    with_lost(admin, MARKUP)
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=5000)
    assert dialog.locator("li").inner_text() == MARKUP[0]["label"]
    assert dialog.locator("img").count() == 0
    assert admin.evaluate("window.broken") is None
    dialog.get_by_role("button", name="Dismiss").click()


def test_dialog_fits_a_phone(webui, admin_credentials):
    phone = webui.sign_in(*admin_credentials, width=390, height=844)
    with_lost(phone, TWO)
    dialog = phone.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=5000)
    box = dialog.locator("h2").locator("xpath=..").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 390, "the dialog is not cut off"
    assert dialog.get_by_role("button", name="Dismiss").is_visible()
    dialog.get_by_role("button", name="Dismiss").click()


def test_guest_is_not_asked_and_not_told(guest):
    sent = with_lost(guest, ONE)
    assert guest.locator(DIALOG).count() == 0
    assert sent == {"asked": 0, "acknowledged": 0}, "the question is for administrators"


def test_no_page_errors(admin, guest, webui):
    admin.unroute_all()
    guest.unroute_all()
    assert webui.errors == []
