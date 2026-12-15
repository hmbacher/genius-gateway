"""The Home Assistant Integration card of the MQTT page.

The card shows no box while nothing is about to change: what the settings mean is behind the info icons, and
the warning about renamed entities belongs to the moment the setting is switched on. Here the settings are
made up in the browser and nothing is applied.
"""
import pytest

pytestmark = pytest.mark.ui

EXPAND = ("xpath=//span[normalize-space()='Home Assistant Integration']/ancestor::*[.//button[contains(@class,"
          "'btn-circle')]][1]//button[contains(@class,'btn-circle')]")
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


def open_page(page):
    """Open the MQTT page. Returns what the page tried to apply, counted - nothing the tests do may reach
    Dev-GG."""
    sent = {}

    def settings(route):  # read as they are
        if route.request.method == "POST":
            sent["applied"] = sent.get("applied", 0) + 1
            return route.fulfill(status=400, json={})
        route.continue_()

    page.unroute_all()
    page.route("**/rest/haSettings", settings)
    page.goto(page.url.split("/", 3)[0] + "//" + page.url.split("/", 3)[2] + "/connections/mqtt",
              wait_until="domcontentloaded")
    page.wait_for_selector("text=Home Assistant Integration", timeout=60000)
    page.wait_for_timeout(2500)
    return sent


def open_card(page):
    page.locator(EXPAND).first.click()
    page.locator(RENAME).wait_for(state="visible", timeout=10000)
    page.wait_for_timeout(600)


@pytest.mark.parametrize("width", [1280, 390])
def test_the_card_has_no_box_until_something_is_about_to_change(webui, admin_credentials, dev_gg, width):
    """Nothing changed: no box. What the settings mean is behind the info icons. The warning about renamed
    entities belongs to the moment the setting is switched on."""
    before = dev_gg.get("/rest/haSettings")
    page = webui.sign_in(*admin_credentials, width=width, height=1700)
    sent = open_page(page)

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
    open_page(page)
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


def test_no_page_errors(webui):
    assert webui.errors == []
