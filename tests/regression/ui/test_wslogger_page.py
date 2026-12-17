"""The WebSocket Logger page (Gateway > WebSocket Logger): the logger token is generated, replaced and
revoked with the icon buttons of its row. The page does not show the token unless asked to - not in its row
and not in the URL -, and copies it and the URL with it.

Afterwards Dev-GG has a logger token again or none, as before - the token it had cannot be put back: the
gateway makes them up itself. Token values are kept out of the report (Secret, and no value in an assert).
"""
import pytest

from bench.env import Secret

pytestmark = pytest.mark.ui

SETTINGS = "/rest/wslogger"
TOKEN = "/rest/wslogger/token"
SHOWN = "[data-testid=wslogger-token]"
GENERATE = "[data-testid=wslogger-token-generate]"
REVOKE = "[data-testid=wslogger-token-revoke]"
SHOW, COPY_TOKEN = "[data-testid=wslogger-token-show]", "[data-testid=wslogger-token-copy]"
URL, COPY_URL = "[data-testid=wslogger-url]", "[data-testid=wslogger-url-copy]"
HIDDEN = "\u2022" * 12
# What the page copies, taken where it leaves the page: the selected field of the copy without HTTPS
RECORD_COPY = """() => { window.__copied = undefined; if (!window.__copyHook) { window.__copyHook = true;
    document.addEventListener('copy', () => { const el = document.activeElement;
        window.__copied = el && 'value' in el ? el.value : String(document.getSelection()); }, true); } }"""
NONE = "None - only signed-in users can connect"


@pytest.fixture
def no_logger_token(dev_gg):
    was_set = bool(dev_gg.get(SETTINGS).get("accessTokenSet"))
    dev_gg.request("DELETE", TOKEN).raise_for_status()
    yield
    if was_set:
        dev_gg.post(TOKEN)
    else:
        dev_gg.request("DELETE", TOKEN).raise_for_status()


def token_of(dev_gg):
    return Secret(dev_gg.get(TOKEN)["token"])


def shows(page, token):
    """Whether the row shows this token (compared here, so that no token ends up in a failure message)."""
    return page.locator(SHOWN).inner_text().strip() == token


def url_shows(page, token):
    """Whether the URL row ends with this token (compared here, like shows)."""
    return page.locator(URL).inner_text().strip().endswith("access_token=" + str(token))


def is_url_with(url, token):
    """Whether a copied text is the address of the logger with this token (compared here, like shows)."""
    return str(url).startswith("ws") and str(url).endswith("/ws/logger?access_token=" + str(token))


def on_page(page, token):
    """Whether the token is anywhere in what the page shows."""
    return str(token) in page.locator("body").inner_text()


def hides(page):
    """The row and the URL show dots in place of the token."""
    return page.locator(SHOWN).inner_text().strip() == HIDDEN and page.locator(URL).inner_text().strip().endswith(
        "access_token=" + HIDDEN)


def copied_by(page, button):
    """Click a copy button; what it copied, as a Secret."""
    page.evaluate(RECORD_COPY)
    page.locator(button).click()
    page.wait_for_function("() => window.__copied !== undefined", timeout=5000)
    return Secret(page.evaluate("() => window.__copied"))


def test_logger_token_is_generated_replaced_and_revoked_from_the_page(webui, admin, dev_gg, no_logger_token):
    if not dev_gg.get(SETTINGS).get("wsLoggerEnabled"):
        pytest.skip("the WebSocket Logger of Dev-GG is disabled: the page shows no token row")
    webui.goto(admin, "/gateway/wslogger", GENERATE)
    generate, revoke, dialog = admin.locator(GENERATE), admin.locator(REVOKE), admin.locator("[role=dialog]")

    # Without a token: the one button of the row generates one, and nothing is asked
    admin.get_by_text(NONE).wait_for(timeout=10000)
    assert generate.get_attribute("aria-label") == "Generate a token"
    assert "btn-primary" in generate.get_attribute("class"), "the one thing to do in this row stands out"
    assert revoke.count() == 0, "nothing to revoke yet"
    generate.click()
    admin.wait_for_function("() => document.querySelector('%s')" % REVOKE, timeout=10000)
    first = token_of(dev_gg)
    assert len(first) == 32
    assert dialog.count() == 0, "generating the first token is not asked about"

    # The page does not show the token unless asked to: neither in its row nor in the URL
    show = admin.locator(SHOW)
    assert hides(admin) and not on_page(admin, first), "a new token is hidden"
    assert show.get_attribute("aria-label") == "Show the token" and show.get_attribute("aria-pressed") == "false"
    show.click()
    assert shows(admin, first), "the row shows the token the gateway has"
    assert url_shows(admin, first), "and so does the URL"
    assert show.get_attribute("aria-label") == "Hide the token" and show.get_attribute("aria-pressed") == "true"
    show.click()
    assert hides(admin) and not on_page(admin, first), "hidden again"

    # Both are copied while the token is hidden
    assert copied_by(admin, COPY_TOKEN) == first
    admin.get_by_text("Token copied.").wait_for(timeout=5000)
    assert is_url_with(copied_by(admin, COPY_URL), first)
    admin.get_by_text("URL copied.").wait_for(timeout=5000)
    assert hides(admin), "copying does not show it"

    # With a token: both buttons are icons with a name for screen readers and a tooltip
    assert generate.get_attribute("aria-label") == "Replace the token"
    assert "btn-primary" not in generate.get_attribute("class")
    assert revoke.get_attribute("aria-label") == "Revoke the token"
    assert generate.inner_text().strip() == "" and revoke.inner_text().strip() == "", "icons only"
    tips = admin.locator(SHOWN).locator("xpath=ancestor::div[contains(@class,'rounded-box')][1]").locator(
        ".tooltip").evaluate_all("els => els.map((el) => el.dataset.tip)")
    assert tips == ["Show the token", "Copy the token", "Replace the token", "Revoke the token"], tips

    # Replacing is asked about first; Abort keeps the token
    generate.click()
    dialog.get_by_role("button", name="Abort", exact=True).click()
    admin.wait_for_function("() => !document.querySelector('[role=dialog]')", timeout=5000)
    assert token_of(dev_gg) == first, "aborted: still the first token"
    generate.click()
    dialog.get_by_role("button", name="Replace", exact=True).click()
    admin.wait_for_function("() => !document.querySelector('[role=dialog]')", timeout=5000)
    admin.wait_for_timeout(1500)
    second = token_of(dev_gg)
    assert len(second) == 32 and second != first, "a new token took the place of the first"
    assert hides(admin) and not on_page(admin, second), "the new token is hidden as well"
    show.click()
    assert shows(admin, second)
    webui.goto(admin, "/gateway/wslogger", SHOW)
    assert hides(admin) and not on_page(admin, second), "showing it is not kept: every visit starts without the token"

    # Revoking is asked about first as well, and leaves the row as it was at the start
    revoke.click()
    dialog.get_by_role("button", name="Abort", exact=True).click()
    admin.wait_for_function("() => !document.querySelector('[role=dialog]')", timeout=5000)
    assert token_of(dev_gg) == second, "aborted: still the second token"
    revoke.click()
    dialog.get_by_role("button", name="Revoke", exact=True).click()
    admin.get_by_text(NONE).wait_for(timeout=10000)
    assert token_of(dev_gg) == ""
    assert revoke.count() == 0 and generate.get_attribute("aria-label") == "Generate a token"
    assert admin.locator(SHOW).count() == 0 and admin.locator(COPY_TOKEN).count() == 0, "nothing to show or copy"
    assert admin.locator(COPY_URL).count() == 0
    assert admin.locator(URL).inner_text().strip().endswith("access_token=<token>")
