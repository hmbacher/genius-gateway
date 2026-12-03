"""A release check that fails says why - in the header and on the Firmware Update page.

"GitHub cannot be reached" and "GitHub's limit of requests is used up" call for different things: check the
internet connection of the gateway, or wait. The gateway tells them apart (error_code of
/rest/github-release, see device/test_system_endpoints.py); here the page gets made-up answers of the
gateway and must turn each into the right words. Nothing reaches GitHub, nothing is changed on Dev-GG.
"""
import pytest

pytestmark = pytest.mark.ui

INDICATOR = "[data-update-check-failed]"
RESET = 1796158800  # a made-up time at which GitHub answers again


def failure(code, text, **more):
    return dict({"success": False, "error": text, "error_code": code, "current_version": "1.6.2",
                 "build_target": "gg-v1_0"}, **more)


RATE_LIMITED = failure("rate_limited", "GitHub's limit of requests is used up - it answers again later", retry_at=RESET)
UNREACHABLE = failure("unreachable", "The gateway cannot reach GitHub - check its internet connection")
REFUSED = failure("refused", "GitHub refused the request (HTTP 500)")


def header_with(webui, page, answer):
    """Load the overview while the gateway answers the release check with `answer`: (code, tooltip)."""
    page.route("**/rest/github-release*", lambda route: route.fulfill(json=answer))
    try:
        webui.goto(page, "/", INDICATOR, settle=500)
        indicator = page.locator(INDICATOR)
        return indicator.get_attribute("data-update-check-failed"), indicator.get_attribute("data-tip")
    finally:
        page.unroute("**/rest/github-release*")


def local_time(page, unix_time):
    """The time of day as the browser of the test writes it."""
    return page.evaluate("t => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })",
                         unix_time)


def test_used_up_limit_is_named_with_the_time_it_ends(webui, admin):
    code, tip = header_with(webui, admin, RATE_LIMITED)
    assert code == "rate_limited"
    assert tip == "GitHub's limit of requests is used up - try again after %s" % local_time(admin, RESET)
    assert "internet connection" not in tip, "the connection is fine"


def test_used_up_limit_without_a_time_says_later(webui, admin):
    answer = {key: value for key, value in RATE_LIMITED.items() if key != "retry_at"}
    code, tip = header_with(webui, admin, answer)
    assert (code, tip) == ("rate_limited", "GitHub's limit of requests is used up - try again later")


def test_github_not_reachable_points_at_the_internet_connection(webui, admin):
    code, tip = header_with(webui, admin, UNREACHABLE)
    assert (code, tip) == ("unreachable", "The gateway cannot reach GitHub - check its internet connection")


def test_another_failure_is_told_in_the_words_of_the_gateway(webui, admin):
    code, tip = header_with(webui, admin, REFUSED)
    assert (code, tip) == ("refused", "GitHub refused the request (HTTP 500)")


@pytest.mark.parametrize("answer, expected", [
    (RATE_LIMITED, "GitHub's limit of requests is used up - try again after "),
    (UNREACHABLE, "The gateway cannot reach GitHub - check its internet connection"),
], ids=["limit used up", "not reachable"])
def test_firmware_update_page_says_why_the_list_is_missing(webui, admin, answer, expected):
    admin.route("**/rest/github-release*", lambda route: route.fulfill(json=answer))
    try:
        webui.goto(admin, "/system/update", ".alert-error", settle=500)
        text = " ".join(admin.locator(".alert-error").first.inner_text().split())
    finally:
        admin.unroute("**/rest/github-release*")
    assert "Unable to fetch firmware releases" in text and expected in text


def test_no_page_errors(webui):
    assert webui.errors == []
