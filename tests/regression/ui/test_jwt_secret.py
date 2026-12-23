"""The JWT secret changed on the Users page: every token signed with the old secret stops working at once, a
new sign-in works - and with the old secret back, so do the old tokens (they never expire). The security
settings hold the passwords of the users, so the suite never reads them over REST: it types the new secret
into the page, and the old one it reads there to put it back is never printed.
"""
import secrets

import pytest

from bench.env import Secret
from bench.gateway import Gateway

pytestmark = [pytest.mark.ui, pytest.mark.slow]

CHECK = "/rest/verifyAuthorization"


def set_secret(webui, page, value):
    webui.goto(page, "/user", "#secret")
    page.locator("#secret").fill(value)
    page.get_by_role("button", name="Apply", exact=True).click()
    page.wait_for_timeout(2500)


def token_of(gateway):
    return Secret(gateway.session.headers["Authorization"])


@pytest.fixture(scope="module")
def change(webui, dev_gg, guest_gg, admin_credentials):
    """The secret changed and put back, with what the tokens were worth at every step. Only status codes and
    yes/no answers leave this fixture."""
    seen = {}
    page = webui.sign_in(*admin_credentials)
    webui.goto(page, "/user", "#secret")
    old = Secret(page.locator("#secret").input_value())
    new = Secret("gg-regression-" + secrets.token_hex(16))
    seen["old secret shown"] = len(old) > 0
    seen["before"] = (dev_gg.request("GET", CHECK).status_code, guest_gg.request("GET", CHECK).status_code)
    restored = False
    try:
        set_secret(webui, page, new)
        seen["after change"] = (dev_gg.request("GET", CHECK).status_code, guest_gg.request("GET", CHECK).status_code)
        fresh = Gateway(dev_gg.base, *admin_credentials)
        seen["new sign-in"] = fresh.request("GET", CHECK).status_code
        seen["new token differs"] = token_of(fresh) != token_of(dev_gg)
        seen["admin read with the old token"] = dev_gg.request("GET", "/rest/gateway-settings").status_code
        # the page was signed in with the old secret: its next request is refused and it asks for a login
        page.goto(dev_gg.base + "/user", wait_until="domcontentloaded")
        seen["page asks for a login"] = page.locator("input[type=password]").first.is_visible(timeout=20000) \
            if _wait_for_login(page) else False

        page = webui.sign_in(*admin_credentials)
        webui.goto(page, "/user", "#secret")
        seen["new secret stored"] = page.locator("#secret").input_value() == new
        set_secret(webui, page, old)
        restored = True
        seen["after restore"] = (dev_gg.request("GET", CHECK).status_code, guest_gg.request("GET", CHECK).status_code)
        seen["token of the meantime"] = fresh.request("GET", CHECK).status_code
    finally:
        if not restored:
            # whatever secret is in force: the sessions of the run must go on
            dev_gg.sign_in()
            guest_gg.sign_in()
    yield seen
    webui.close()


def _wait_for_login(page):
    try:
        page.wait_for_selector("input[type=password]", timeout=20000)
        return True
    except Exception:  # noqa: BLE001 - no login form: the test reports it
        return False


def test_secret_is_shown_to_the_administrator(change):
    assert change["old secret shown"]
    assert change["before"] == (200, 200)


def test_old_tokens_stop_working_at_once(change):
    assert change["after change"] == (401, 401), "administrator and non-admin user"
    assert change["admin read with the old token"] in (401, 403)


def test_open_page_asks_for_a_login(change):
    assert change["page asks for a login"]


def test_new_sign_in_works_with_the_new_secret(change):
    assert change["new sign-in"] == 200
    assert change["new token differs"]
    assert change["new secret stored"]


def test_old_secret_back_makes_the_old_tokens_valid_again(change):
    """Tokens carry no expiry: the secret is all that makes them valid."""
    assert change["after restore"] == (200, 200)
    assert change["token of the meantime"] == 401


def test_sessions_of_the_run_go_on(dev_gg, guest_gg, change):
    assert dev_gg.request("GET", CHECK).status_code == 200
    assert guest_gg.request("GET", CHECK).status_code == 200
