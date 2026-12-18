"""Browser fixtures for the tests of the web interface."""
import pytest
from playwright.sync_api import sync_playwright

from bench.webui import WebUi


@pytest.fixture(scope="session")
def playwright_instance():
    """Playwright itself, for a test that needs a browser of its own (started with other options)."""
    with sync_playwright() as pw:
        yield pw


@pytest.fixture(scope="session")
def browser(playwright_instance):
    chromium = playwright_instance.chromium.launch(headless=True)
    yield chromium
    chromium.close()


@pytest.fixture(scope="module")
def webui(request, browser, dev_gg):
    """The web interface of Dev-GG for the tests of one file. Sign in with webui.sign_in(*credentials).
    With --ui-base the pages come from that address - a dev server in front of Dev-GG - in place of the
    interface the firmware holds."""
    base = request.config.getoption("--ui-base")
    if base and (request.config.getoption("--release") or request.config.getoption("--profile") == "release"):
        pytest.fail("--ui-base in a release run: a release is tested with the interface its firmware holds")
    ui = WebUi(browser, (base or dev_gg.base).rstrip("/"), firmware=dev_gg.system_status())
    yield ui
    ui.close()


@pytest.fixture(scope="module")
def admin(webui, admin_credentials):
    """A page signed in as administrator, on the overview."""
    return webui.sign_in(*admin_credentials)


@pytest.fixture(scope="module")
def guest(webui, guest_credentials):
    """A page signed in as the non-admin user, on the overview."""
    return webui.sign_in(*guest_credentials)
