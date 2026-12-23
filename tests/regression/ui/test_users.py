"""Users on the Users page: a made-up user is added, made administrator and deleted - and its role and its
tokens follow every change.

The page is used as an administrator uses it; the suite itself never reads the security settings (they hold
the passwords). The made-up user gets a random password and is deleted at the end, whatever happened.
"""
import secrets

import pytest
import requests

from bench.gateway import Gateway
from bench.webui import DIALOG

pytestmark = pytest.mark.ui

ADMIN_ONLY = "/rest/gateway-settings"
SIGNED_IN = "/rest/systemStatus"


@pytest.fixture(scope="module")
def made_up(dev_gg):
    """(name, password) of the made-up user."""
    return "gg-test-%s" % secrets.token_hex(3), secrets.token_urlsafe(16)


def _sign_in(dev_gg, name, password):
    """A session of the made-up user, None if the sign-in is refused."""
    try:
        return Gateway(dev_gg.base, name, password)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 401:
            return None
        raise


def _open_users(webui, page):
    webui.goto(page, "/user", "table")


def _row(page, name):
    return page.locator("tr", has_text=name)


def _saved(page):
    """The page shows a change at once and sends it afterwards: what follows waits for the gateway's answer."""
    return page.expect_response(
        lambda r: r.url.endswith("/rest/securitySettings") and r.request.method == "POST" and r.status == 200,
        timeout=15000)


def _delete_in_ui(page, name):
    _row(page, name).locator("button").nth(1).click()
    with _saved(page):
        page.get_by_role("button", name="Yes").click()
    page.wait_for_function("name => ![...document.querySelectorAll('td')].some(td => td.innerText.trim() === name)",
                           arg=name, timeout=15000)


@pytest.fixture(scope="module")
def users_page(webui, admin, dev_gg, made_up):
    _open_users(webui, admin)
    yield admin
    name, password = made_up
    if _sign_in(dev_gg, name, password) is not None:  # a test stopped half-way
        _open_users(webui, admin)
        _delete_in_ui(admin, name)
    assert _sign_in(dev_gg, name, password) is None, "the made-up user is gone"


def test_add_user(users_page, dev_gg, made_up):
    name, password = made_up
    users_page.locator("div.relative.w-full > button.btn-primary").click()  # the add button above the table
    dialog = users_page.locator(DIALOG)
    dialog.locator("#username").fill(name)
    dialog.locator("#pwd").fill(password)
    assert not dialog.locator("input[type=checkbox]").is_checked(), "a new user is no administrator"
    with _saved(users_page):
        dialog.get_by_role("button", name="Save").click()
    _row(users_page, name).wait_for(timeout=15000)

    user = _sign_in(dev_gg, name, password)
    assert user is not None, "the new user can sign in"
    assert user.request("GET", SIGNED_IN).status_code == 200
    assert user.request("GET", ADMIN_ONLY).status_code in (401, 403), "no administrator rights"


def test_new_user_has_no_admin_mark(users_page, made_up):
    assert _row(users_page, made_up[0]).locator("td").nth(1).locator("svg").count() == 0


def test_make_user_administrator(users_page, dev_gg, made_up):
    name, password = made_up
    before = _sign_in(dev_gg, name, password)
    _row(users_page, name).locator("button").nth(0).click()
    dialog = users_page.locator(DIALOG)
    assert dialog.locator("#username").is_disabled(), "the name of a user cannot be changed"
    dialog.locator("input[type=checkbox]").check()
    with _saved(users_page):
        dialog.get_by_role("button", name="Save").click()
    _row(users_page, name).locator("td").nth(1).locator("svg").wait_for(timeout=15000)

    assert before.request("GET", "/rest/verifyAuthorization").status_code == 401, \
        "a token issued before the role changed is no longer valid"
    admin = _sign_in(dev_gg, name, password)
    assert admin.request("GET", ADMIN_ONLY).status_code == 200, "administrator rights after signing in again"


def test_delete_user(users_page, dev_gg, made_up):
    name, password = made_up
    before = _sign_in(dev_gg, name, password)
    _delete_in_ui(users_page, name)
    assert _sign_in(dev_gg, name, password) is None, "the deleted user cannot sign in"
    assert before.request("GET", "/rest/verifyAuthorization").status_code == 401, "its token is no longer valid"


def test_other_users_still_sign_in(dev_gg, admin_credentials, guest_credentials):
    assert _sign_in(dev_gg, *admin_credentials) is not None
    assert _sign_in(dev_gg, *guest_credentials) is not None
