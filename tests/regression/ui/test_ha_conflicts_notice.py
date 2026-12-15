"""Several gateways on one Home Assistant: what the web interface shows.

A gateway that sees another one publish its smoke detectors or alarm lines tells administrators in a dialog
until one of them confirms it, and the Home Assistant Integration card names them. There the report has the
button "Separate devices of this gateway", which asks before it does that. The card shows no box while there
is nothing to report and nothing about to change. Here the answer of the gateway is made up in the browser
and nothing is applied - test_ha_own_devices.py separates the devices of Dev-GG and makes Dev-GG find
another gateway.
"""
import pytest

pytestmark = pytest.mark.ui

DIALOG = "[role=dialog]"
OTHER = "genius-gateway-decaf00000002"
DETECTOR = {"id": "genius-900227", "name": "Genius Plus X", "area": "Regression Living Room", "other": OTHER,
            "seconds": 12}
LINE = {"id": "genius-alarmline-2119672232", "name": "Alarm Line 'Regression line'", "area": "", "other": OTHER,
        "seconds": 12}
MARKUP = {"id": "genius-900228", "name": "Genius Plus X", "area": "<img src=x onerror=window.broken=1> & Cellar",
          "other": OTHER, "seconds": 3}
EXPAND = ("xpath=//span[normalize-space()='Home Assistant Integration']/ancestor::*[.//button[contains(@class,"
          "'btn-circle')]][1]//button[contains(@class,'btn-circle')]")
CARD_ALERT = "[data-testid='ha-conflicts']"
SEPARATE = "[data-testid='ha-separate']"
FORM = "form.fieldset:has-text('Update entity IDs')"
RENAME = "label:has-text('Update entity IDs') input[type=checkbox]"
RENAME_WARNING = "[data-testid='ha-rename-warning']"
# What reaches past the right edge of the form: a label that does not wrap pushes its row out of the card
PAST_THE_EDGE = """form => { const edge = form.getBoundingClientRect().right; const out = [];
    for (const el of form.querySelectorAll('label, span, button, input, div.alert')) {
        const b = el.getBoundingClientRect();
        if (b.width > 0 && b.right > edge + 1) out.push(el.tagName + ' ' + (el.innerText || '').slice(0, 40));
    } return out; }"""
# Each corner and the centre of the element belong to it and lie inside the window: nothing lies over it,
# and no element around it cuts it off
SHOWN_IN_FULL = """el => { const b = el.getBoundingClientRect();
    return [[b.left+2,b.top+2],[b.right-2,b.top+2],[b.left+2,b.bottom-2],[b.right-2,b.bottom-2],
            [(b.left+b.right)/2,(b.top+b.bottom)/2]].every(([x,y]) => {
        const hit = document.elementFromPoint(x,y); return !!hit && el.contains(hit); }); }"""


def with_conflicts(page, conflicts, unseen=True, path="/"):
    """Open a page with this answer to the question for conflicts. Returns what the page sent, counted:
    {"asked": n, "acknowledged": n}, and "separated": n once the page asked for that; a confirmation makes the
    answer "seen" and separating ends the report, as the gateway does."""
    sent = {"asked": 0, "acknowledged": 0}
    answer = {"unseen": unseen, "conflicts": conflicts}

    def asked(route):
        sent["asked"] += 1
        route.fulfill(json=answer)

    def acknowledge(route):
        sent["acknowledged"] += 1
        answer["unseen"] = False
        route.fulfill(json={"success": True})

    def separate(route):
        sent["separated"] = sent.get("separated", 0) + 1
        answer["conflicts"] = []
        route.fulfill(json={"success": True})

    def settings(route):  # read as they are; nothing the tests do may be applied
        if route.request.method == "POST":
            sent["applied"] = sent.get("applied", 0) + 1
            return route.fulfill(status=400, json={})
        route.continue_()

    page.unroute_all()
    page.route("**/rest/haConflicts", asked)
    page.route("**/rest/haConflicts/acknowledge", acknowledge)
    page.route("**/rest/haConflicts/separate", separate)
    page.route("**/rest/haSettings", settings)
    page.goto(page.url.split("/", 3)[0] + "//" + page.url.split("/", 3)[2] + path, wait_until="domcontentloaded")
    if path == "/":
        page.wait_for_selector("[data-condition], .alert:has-text('No Genius devices set up yet')", timeout=60000)
    else:
        page.wait_for_selector("text=Home Assistant Integration", timeout=60000)
    page.wait_for_timeout(2500)
    return sent


def open_card(page):
    page.locator(EXPAND).first.click()
    page.locator(RENAME).wait_for(state="visible", timeout=10000)
    page.wait_for_timeout(600)


def test_no_dialog_while_nobody_else_publishes(admin):
    """The answer of Dev-GG itself."""
    assert admin.locator(DIALOG).count() == 0


def test_administrator_is_told(admin):
    sent = with_conflicts(admin, [DETECTOR, LINE])
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=5000)
    text = " ".join(dialog.inner_text().split())
    assert "Home Assistant: two gateways publish the same devices" in text
    assert "Another gateway (%s) publishes these to Home Assistant as well" % OTHER in text
    assert dialog.locator("li").all_inner_texts() == ["Genius Plus X (Regression Living Room)",
                                                      "Alarm Line 'Regression line'"]
    assert "Home Assistant follows only one of the gateways" in text
    assert ("To end this, use Separate devices of this gateway on one of the gateways, under Connections > MQTT > "
            "Home Assistant Integration.") in text
    assert sent == {"asked": 1, "acknowledged": 0}, "nothing is confirmed by showing it"


def test_confirming_tells_the_gateway_and_the_dialog_does_not_come_back(admin):
    sent = with_conflicts(admin, [DETECTOR])
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=5000)
    assert "publishes this to Home Assistant as well" in " ".join(dialog.inner_text().split())
    dialog.get_by_role("button", name="Dismiss").click()
    dialog.wait_for(state="detached", timeout=5000)
    admin.wait_for_timeout(500)
    assert sent["acknowledged"] == 1
    admin.reload(wait_until="domcontentloaded")
    admin.wait_for_selector("[data-condition], .alert:has-text('No Genius devices set up yet')", timeout=60000)
    admin.wait_for_timeout(2500)
    assert admin.locator(DIALOG).count() == 0, "confirmed: listed, but not shown again"


def test_location_is_shown_as_text_not_as_markup(admin):
    with_conflicts(admin, [MARKUP])
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=5000)
    assert dialog.locator("li").inner_text() == "Genius Plus X (%s)" % MARKUP["area"]
    assert dialog.locator("img").count() == 0
    assert admin.evaluate("window.broken") is None
    dialog.get_by_role("button", name="Dismiss").click()


def test_guest_is_not_asked_and_not_told(guest):
    sent = with_conflicts(guest, [DETECTOR])
    assert guest.locator(DIALOG).count() == 0
    assert sent == {"asked": 0, "acknowledged": 0}, "the question is for administrators"


def test_the_card_names_them_also_after_the_notice_was_confirmed(admin):
    with_conflicts(admin, [DETECTOR, LINE], unseen=False, path="/connections/mqtt")
    assert admin.locator(DIALOG).count() == 0
    open_card(admin)
    text = " ".join(admin.locator(CARD_ALERT + " > span").inner_text().split())
    assert text == ("Another gateway (%s) publishes to Home Assistant as well: Genius Plus X (Regression Living "
                    "Room), Alarm Line 'Regression line'. Home Assistant follows only one of the gateways." % OTHER)
    assert " ".join(admin.locator(SEPARATE).inner_text().split()) == "Separate devices of this gateway"


def test_no_alert_in_the_card_while_nobody_else_publishes(admin):
    with_conflicts(admin, [], unseen=False, path="/connections/mqtt")
    open_card(admin)
    assert admin.locator(CARD_ALERT).count() == 0


@pytest.mark.parametrize("width", [1280, 390])
def test_separating_asks_first(webui, admin_credentials, dev_gg, width):
    """The way out of a conflict is offered where it is reported. It cannot be undone in the web interface
    and costs what was set in Home Assistant, so it is asked for - and the card has no switch for it."""
    before = dev_gg.get("/rest/haSettings")
    page = webui.sign_in(*admin_credentials, width=width, height=1700)
    sent = with_conflicts(page, [DETECTOR], unseen=False, path="/connections/mqtt")
    open_card(page)
    assert page.locator("text=Separate devices for this gateway").count() == 0, "no switch for it"
    button = page.locator(SEPARATE)
    assert button.evaluate(SHOWN_IN_FULL)
    assert page.locator(FORM).evaluate(PAST_THE_EDGE) == [], "nothing reaches past the form"
    assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth"), "no sideways scrolling"

    button.click()
    dialog = page.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=5000)
    page.wait_for_timeout(600)
    text = " ".join(dialog.inner_text().split())
    assert "Separate devices of this gateway" in text
    assert "become devices of their own in Home Assistant, next to those of the other gateway" in text
    assert "what was set for them there - areas, names, entity IDs - is lost" in text
    assert "This cannot be undone in the web interface." in text
    assert dialog.locator("div.rounded-box").first.evaluate(SHOWN_IN_FULL)
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    dialog.wait_for(state="detached", timeout=5000)
    page.wait_for_timeout(500)
    assert "separated" not in sent, "cancelled: nothing was asked of the gateway"
    assert page.locator(CARD_ALERT).count() == 1

    button.click()
    dialog.wait_for(state="visible", timeout=5000)
    dialog.get_by_role("button", name="Separate", exact=True).click()
    dialog.wait_for(state="detached", timeout=5000)
    page.wait_for_selector("text=The devices of this gateway are being separated in Home Assistant.", timeout=5000)
    assert sent["separated"] == 1
    page.wait_for_timeout(1000)
    assert page.locator(CARD_ALERT).count() == 0, "the report is gone with the conflict"
    assert "applied" not in sent and dev_gg.get("/rest/haSettings") == before, "nothing was applied"
    page.unroute_all()


@pytest.mark.parametrize("width", [1280, 390])
def test_the_card_has_no_box_until_something_is_about_to_change(webui, admin_credentials, dev_gg, width):
    """Nothing to report and nothing changed: no box. What the settings mean is behind the info icons. The
    warning about renamed entities belongs to the moment the setting is switched on."""
    before = dev_gg.get("/rest/haSettings")
    page = webui.sign_in(*admin_credentials, width=width, height=1700)
    sent = with_conflicts(page, [], unseen=False, path="/connections/mqtt")

    def settings(route):  # the setting switched off, whatever Dev-GG has; nothing is applied
        if route.request.method == "POST":
            sent["applied"] = sent.get("applied", 0) + 1
            return route.fulfill(status=400, json={})
        route.fulfill(json=dict(before, rename_entity_ids=False))

    page.route("**/rest/haSettings", settings)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("text=Home Assistant Integration", timeout=60000)
    page.wait_for_timeout(2500)
    open_card(page)
    form = page.locator(FORM)
    assert form.locator(".alert").count() == 0, "no box at rest"
    assert form.evaluate(PAST_THE_EDGE) == [], "nothing reaches past the form"

    for label, text in (("About the Home Assistant integration", "appear in Home Assistant by themselves"),
                        ("About entity IDs that follow the location", "changing the location of a smoke detector")):
        page.get_by_role("button", name=label).click()
        page.wait_for_timeout(600)
        info = page.locator("[role=dialog]:has-text('%s')" % text)
        assert info.count() == 1, label
        assert info.evaluate(SHOWN_IN_FULL), "%s: shown in full - the card does not cut it off" % label
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)

    rename = page.locator(RENAME)
    assert not rename.is_checked()
    rename.click()
    page.wait_for_timeout(800)
    warning = page.locator(RENAME_WARNING)
    assert "renames the entities of all smoke detectors in Home Assistant at once" in " ".join(
        warning.inner_text().split())
    assert warning.evaluate(SHOWN_IN_FULL)
    assert form.evaluate(PAST_THE_EDGE) == [], "nothing reaches past the form with the change marked"
    assert not page.evaluate("() => document.documentElement.scrollWidth > innerWidth"), "no sideways scrolling"
    rename.click()
    page.wait_for_timeout(600)
    assert page.locator(RENAME_WARNING).count() == 0, "switched back: nothing to warn about"
    assert "applied" not in sent and dev_gg.get("/rest/haSettings") == before, "nothing was applied"
    page.unroute_all()


@pytest.mark.parametrize("width", [1280, 390])
def test_no_warning_while_the_rename_setting_is_just_on(webui, admin_credentials, dev_gg, width):
    before = dev_gg.get("/rest/haSettings")
    page = webui.sign_in(*admin_credentials, width=width, height=1700)
    with_conflicts(page, [], unseen=False, path="/connections/mqtt")
    page.route("**/rest/haSettings", lambda route: route.fulfill(json=dict(before, rename_entity_ids=True))
               if route.request.method == "GET" else route.fulfill(status=400, json={}))
    page.reload(wait_until="domcontentloaded")
    page.wait_for_selector("text=Home Assistant Integration", timeout=60000)
    page.wait_for_timeout(2500)
    open_card(page)
    rename = page.locator(RENAME)
    assert rename.is_checked()
    assert page.locator(FORM).locator(".alert").count() == 0
    rename.click()
    page.wait_for_timeout(800)
    assert page.locator(RENAME_WARNING).count() == 0, "switching it off renames nothing"
    assert dev_gg.get("/rest/haSettings") == before, "nothing was applied"
    page.unroute_all()


def test_no_page_errors(admin, guest, webui):
    admin.unroute_all()
    guest.unroute_all()
    assert webui.errors == []
