"""While the radio is switched off the web interface does not offer what would be sent over it or needs it:
line test, fire alarm and commissioning of an alarm line, the adoption of a line that is not registered, and
finding smoke detectors over the radio. The buttons are there, but disabled - the banner below the top bar says
why. The made-up alarm line is adopted first (the simulator starts a line test, Dev-GG sends its stop).
"""
import pytest

from bench import testdata

pytestmark = pytest.mark.ui

RADIO, STATUS = "/rest/cc1101/radio", "/rest/cc1101/status"
BANNER = "[data-radio-off]"
LINE, HEARD = testdata.TEST_LINE + 0x0D, testdata.TEST_LINE + 0x0C
NAME = "Regression radio off"
SENT = ["Start commissioning", "Start line test", "Trigger fire alarm", "Stop fire alarm", "Adopt alarm line"]
NOT_SENT = ["Edit alarm line", "Delete alarm line", "Forget alarm line"]
FIND = "button[aria-label='Find smoke detectors']"


@pytest.fixture(scope="module", autouse=True)
def line(dev_gg, register_lines):
    """A made-up line of the gateway and one that is only listed."""
    found = dev_gg.lines()
    register_lines(found + [testdata.alarm_line(NAME, LINE)])
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Regression radio off, heard", HEARD)])
    yield
    dev_gg.post(RADIO, {"on": True})
    dev_gg.set_lines(found)


@pytest.fixture(autouse=True)
def radio_on_afterwards(dev_gg):
    assert dev_gg.get(STATUS)["mode"] == "rx"
    yield
    dev_gg.post(RADIO, {"on": True})


def states(page, labels):
    """{label: [enabled?, ...]} of the visible buttons of all lines."""
    return {label: [b.is_enabled() for b in page.locator("button[aria-label='%s']:visible" % label).all()]
            for label in labels}


def open_lines(webui, page):
    webui.goto(page, "/gateway/alarm-lines", "button[aria-label='Start line test']:visible", settle=1500)


def test_send_actions_are_offered_while_the_radio_listens(webui, admin):
    open_lines(webui, admin)
    found = states(admin, SENT)
    assert all(found[label] for label in SENT), "every action has its button: %s" % found
    assert all(all(enabled) for enabled in found.values()), found


def test_send_actions_are_disabled_at_once_when_the_radio_goes_off(webui, admin, dev_gg):
    open_lines(webui, admin)
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    admin.locator(BANNER).wait_for(state="visible", timeout=5000)
    admin.wait_for_timeout(500)
    found = states(admin, SENT)
    assert all(found[label] for label in SENT), "the buttons stay where they are: %s" % found
    assert not any(any(enabled) for enabled in found.values()), "none of them can be pressed: %s" % found
    kept = states(admin, NOT_SENT)
    assert any(any(enabled) for enabled in kept.values()), "editing and deleting a line needs no radio: %s" % kept


def test_send_actions_come_back_with_the_radio(webui, admin, dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    open_lines(webui, admin)
    admin.locator(BANNER).wait_for(state="visible", timeout=5000)  # the page knows the state of the radio
    assert not any(any(enabled) for enabled in states(admin, SENT).values())
    dev_gg.post(RADIO, {"on": True})
    admin.locator(BANNER).wait_for(state="detached", timeout=5000)
    admin.wait_for_timeout(500)
    assert all(all(enabled) for enabled in states(admin, SENT).values())


def test_send_actions_are_disabled_on_a_phone_too(webui, admin_credentials, dev_gg):
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    phone = webui.sign_in(*admin_credentials, width=390, height=844)
    open_lines(webui, phone)
    phone.locator(BANNER).wait_for(state="visible", timeout=5000)
    found = states(phone, SENT)
    assert all(found[label] for label in SENT), found
    assert not any(any(enabled) for enabled in found.values()), found


@pytest.mark.parametrize("path", ["/gateway/smoke-detectors", "/gateway/radio-survey"])
def test_finding_smoke_detectors_is_disabled_while_the_radio_is_off(webui, admin, dev_gg, path):
    webui.goto(admin, path, FIND, settle=1500)
    admin.wait_for_selector(FIND + ":enabled", timeout=10000)  # disabled until the page has its data
    dev_gg.post(RADIO, {"on": False, "seconds": 600})
    admin.locator(BANNER).wait_for(state="visible", timeout=5000)
    admin.wait_for_timeout(500)
    assert not admin.locator(FIND).is_enabled()
    dev_gg.post(RADIO, {"on": True})
    admin.locator(BANNER).wait_for(state="detached", timeout=5000)
    admin.wait_for_timeout(500)
    assert admin.locator(FIND).is_enabled()


def test_no_page_errors(webui):
    assert webui.errors == []
