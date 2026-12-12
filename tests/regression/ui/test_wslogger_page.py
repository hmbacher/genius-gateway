"""The WebSocket Logger page (Gateway > WebSocket Logger): the logger token is generated, replaced and
revoked with the icon buttons of its row.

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
    assert shows(admin, first), "the row shows the token the gateway has"
    assert dialog.count() == 0, "generating the first token is not asked about"

    # With a token: both buttons are icons with a name for screen readers and a tooltip
    assert generate.get_attribute("aria-label") == "Replace the token"
    assert "btn-primary" not in generate.get_attribute("class")
    assert revoke.get_attribute("aria-label") == "Revoke the token"
    assert generate.inner_text().strip() == "" and revoke.inner_text().strip() == "", "icons only"
    tips = admin.locator(SHOWN).locator("xpath=ancestor::div[contains(@class,'rounded-box')][1]").locator(
        ".tooltip").evaluate_all("els => els.map((el) => el.dataset.tip)")
    assert "Replace the token" in tips and "Revoke the token" in tips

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
    assert shows(admin, second)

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
