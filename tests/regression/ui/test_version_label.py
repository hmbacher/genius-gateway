"""The version of the firmware in the web interface: in the footer of the navigation next to the copyright,
and - where the navigation is hidden, as on a phone - at the very bottom of every page.
"""
import pytest

pytestmark = pytest.mark.ui

IN_MENU = ".drawer-side [data-version-label]"
AT_THE_BOTTOM = "[data-version-footer]"
PAGES = ["/", "/gateway/smoke-detectors", "/gateway/alarm-lines", "/gateway/packet-visualizer", "/system/status",
         "/user"]


@pytest.fixture(scope="module")
def version(dev_gg):
    return dev_gg.system_status()["firmware_version"]


@pytest.fixture(scope="module")
def phone(webui, admin_credentials):
    return webui.sign_in(*admin_credentials, width=390, height=844)


def test_version_is_in_the_footer_of_the_navigation(admin, version):
    label = admin.locator(IN_MENU)
    assert label.is_visible()
    assert label.inner_text().strip() == "v" + version
    assert label.get_attribute("title").startswith("Build %s-" % version), "the tooltip names the build"
    row = label.locator("xpath=..")
    assert "hmbacher" in row.inner_text(), "in the row of the copyright"
    assert row.locator("a[href*='github.com']").count() == 1, "and of the GitHub link"


@pytest.mark.parametrize("path", PAGES)
def test_page_does_not_repeat_it_while_the_navigation_is_shown(webui, admin, path):
    webui.goto(admin, path, IN_MENU, settle=800)
    assert admin.locator(AT_THE_BOTTOM).count() == 1
    assert not admin.locator(AT_THE_BOTTOM).is_visible()
    assert admin.locator(IN_MENU).is_visible()


@pytest.mark.parametrize("path", PAGES)
def test_version_is_at_the_bottom_of_every_page_on_a_phone(webui, phone, version, path):
    webui.goto(phone, path, AT_THE_BOTTOM, settle=1500)
    footer = phone.locator(AT_THE_BOTTOM)
    assert footer.count() == 1 and footer.is_visible()
    assert " ".join(footer.inner_text().split()) == "Genius Gateway v" + version
    assert not phone.locator(IN_MENU).is_visible(), "the navigation - and its footer - is hidden"
    box = footer.bounding_box()
    height = phone.evaluate("Math.max(document.documentElement.scrollHeight, window.innerHeight)")
    assert height - 30 <= box["y"] + box["height"] <= height, "at the very bottom of the page"
    assert phone.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "no sideways scrolling"


def test_short_page_does_not_scroll_because_of_it(webui, phone):
    webui.goto(phone, "/user", AT_THE_BOTTOM, settle=1500)
    assert phone.evaluate("document.documentElement.scrollHeight <= window.innerHeight"), \
        "the page fills the screen, not more"


def test_navigation_opened_on_a_phone_shows_it_in_its_footer(webui, phone, version):
    webui.goto(phone, "/", AT_THE_BOTTOM, settle=1500)
    phone.locator("label[for='main-menu'].drawer-button").click()
    phone.locator(IN_MENU).wait_for(state="visible", timeout=3000)
    assert phone.locator(IN_MENU).inner_text().strip() == "v" + version


def test_no_page_errors(webui):
    assert webui.errors == []
