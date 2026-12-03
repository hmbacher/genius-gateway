"""A gateway without smoke detectors: the overview and the smoke detector list say so and offer what makes
sense. Runs only while Dev-GG has no smoke detectors (it changes nothing).
"""
import pytest

from bench.webui import CARDS, GROUP_TOGGLE, ROWS

pytestmark = pytest.mark.ui

LIST = "/gateway/smoke-detectors"
EMPTY_LIST = "p:has-text('No smoke detectors configured yet')"


@pytest.fixture(scope="module", autouse=True)
def empty(dev_gg):
    if dev_gg.devices():
        pytest.skip("Dev-GG has smoke detectors")


def test_overview_points_to_the_list(admin):
    note = admin.locator(".alert", has_text="No Genius devices set up yet")
    assert note.count() == 1
    assert note.locator("a").get_attribute("href") == LIST
    assert admin.locator(CARDS).count() == 0
    assert admin.get_by_role("button", name="End all active alarms").count() == 0


def test_list_says_there_are_none(webui, admin):
    webui.goto(admin, LIST, EMPTY_LIST)
    assert admin.locator(EMPTY_LIST).count() == 1
    assert admin.locator(ROWS).count() == 0
    assert admin.locator(GROUP_TOGGLE).count() == 0, "nothing to group"


@pytest.mark.parametrize("action, enabled", [
    ("Add smoke detector", True),
    ("Probe signal strength of reachable modules", True),
    ("Save smoke detector configuration to file", True),
    ("Generate PDF report", False),
    ("Delete all smoke detectors", False),
])
def test_list_offers_what_makes_sense(admin, action, enabled):
    button = admin.locator("button[aria-label='%s']" % action)
    assert button.count() == 1
    assert button.is_enabled() is enabled


def test_non_admin_user_sees_the_note_without_the_link(guest):
    """The list is for administrators: up to v1.6.2 the guest got a link that led straight back."""
    note = guest.locator(".alert", has_text="No Genius devices set up yet")
    assert note.count() == 1
    assert note.locator("a").count() == 0


def test_non_admin_heart_leads_to_the_overview(guest):
    heart = guest.locator("a[aria-label='Go to overview']")
    assert heart.count() == 1 and heart.get_attribute("href") == "/"


def test_no_page_errors(webui):
    assert webui.errors == []
