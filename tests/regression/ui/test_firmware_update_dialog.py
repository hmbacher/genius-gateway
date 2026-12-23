"""The firmware update dialog ends when an update could not be started.

The dialog follows the reports of the gateway. A request that is turned away before it reaches the update - by
the web server ("Header fields are too long", HTTP 431) or by a proxy in front of the gateway - brings no
report: the dialog must say so and let itself be closed, where it waited without an end before. A file the
gateway itself refuses keeps the gateway's own text.

The refusals of the first kind are made up here (the request never reaches Dev-GG). The one of the second kind
is real: a file that is no application image, which the gateway refuses at its first bytes
(device/test_firmware_upload.py) - nothing is written.
"""
import pytest

pytestmark = pytest.mark.ui

TARGET = "gg-v1_0"
WAITING = "Waiting for update"
CONFIRM = "[role='dialog']:has-text('Confirm')"
NEWER = {"tag_name": "v99.0.0", "name": "Release v99.0.0", "html_url": "https://example.org/releases/v99.0.0",
         "published_at": "2026-12-01T10:00:00Z", "prerelease": False, "breaking": [],
         "assets": [{"name": "GeniusGateway_%s_99-0-0.bin" % TARGET,
                     "browser_download_url": "https://example.org/dl/v99.0.0/%s.bin" % TARGET}]}
LATEST = {"success": True, "tag_name": "99.0.0", "version": "99.0.0", "current_version": "1.0.0",
          "download_url": NEWER["assets"][0]["browser_download_url"], "build_target": TARGET,
          "update_available": True}


def open_update_page(webui, page, status=None):
    """The Firmware Update page with one made-up release. With `status`, uploads and downloads are answered
    with it and do not reach Dev-GG. Returns what the page tried to start."""
    started = {"downloads": 0, "uploads": 0}

    def releases(route):
        if "all=true" not in route.request.url:
            return route.fulfill(json=LATEST)
        route.fulfill(json={"build_target": TARGET, "releases": [NEWER]})

    def turned_away(kind):
        def answer(route):
            started[kind] += 1
            route.fulfill(status=status, content_type="text/plain", body="Header fields are too long")
        return answer

    page.unroute_all()
    page.route("**/rest/github-release*", releases)
    page.route("**/rest/downloadUpdate", turned_away("downloads"))  # a download never reaches Dev-GG
    if status:
        page.route("**/rest/uploadFirmware", turned_away("uploads"))
    webui.goto(page, "/system/update", "text=Github Firmware Manager", settle=1500)
    page.wait_for_selector("a[href$='/v99.0.0']", timeout=20000)
    page.wait_for_timeout(800)
    return started


def choose_file(page, first_byte):
    page.locator("input[type='file']").set_input_files(
        {"name": "firmware.bin", "mimeType": "application/octet-stream", "buffer": first_byte + b"\0" * 63})
    confirm = page.locator(CONFIRM)
    confirm.wait_for(state="visible", timeout=10000)
    confirm.get_by_role("button", name="Upload").click()


def failed_with(page, title, message):
    """The dialog shows the failure with this message; it is closed with its button afterwards."""
    dialog = page.locator("[role='dialog']:has-text('%s')" % title)
    dialog.wait_for(state="visible", timeout=10000)
    dialog.get_by_text(message, exact=True).wait_for(state="visible", timeout=20000)
    page.wait_for_timeout(1500)  # a report that comes late must not put another text there
    text = " ".join(dialog.inner_text().split())
    assert message in text and WAITING not in text
    button = dialog.get_by_role("button", name="Cancel")
    assert button.is_enabled(), "the dialog can be closed"
    button.click()
    dialog.wait_for(state="detached", timeout=10000)


@pytest.mark.parametrize("status", [431, 401, 502], ids=["header fields too long", "not signed in", "proxy"])
def test_an_upload_that_is_turned_away_ends_the_dialog(webui, admin, status):
    started = open_update_page(webui, admin, status=status)
    choose_file(admin, b"\xe9")
    failed_with(admin, "Uploading Firmware", "Upload failed (HTTP %d)" % status)
    assert started["uploads"] == 1
    assert admin.locator("input[type='file']").evaluate("el => el.files.length") == 0, \
        "the same file can be chosen again"


def test_a_second_attempt_starts_afresh(webui, admin):
    started = open_update_page(webui, admin, status=431)
    for attempt in (1, 2):
        choose_file(admin, b"\xe9")
        failed_with(admin, "Uploading Firmware", "Upload failed (HTTP 431)")
        assert started["uploads"] == attempt


def test_a_file_the_gateway_refuses_keeps_the_text_of_the_gateway(webui, admin):
    open_update_page(webui, admin)
    choose_file(admin, b"\x00")  # no application image: refused at the first bytes
    failed_with(admin, "Uploading Firmware", "Wrong firmware for this device")


def test_a_download_that_is_turned_away_ends_the_dialog(webui, admin):
    started = open_update_page(webui, admin, status=431)
    admin.locator("div.grid.items-center", has=admin.locator("a.font-semibold[href$='/v99.0.0']")) \
        .locator("button.btn-circle").click()
    confirm = admin.locator(CONFIRM)
    confirm.wait_for(state="visible", timeout=10000)
    confirm.get_by_role("button", name="Update").click()
    failed_with(admin, "Downloading Firmware", "Failed to start firmware download (HTTP 431)")
    assert started["downloads"] == 1


def test_the_update_button_of_the_header_ends_the_dialog_too(webui, admin):
    started = open_update_page(webui, admin, status=431)
    admin.locator("button[data-tip^='Update to version']").click()
    confirm = admin.locator(CONFIRM)
    confirm.wait_for(state="visible", timeout=15000)
    confirm.get_by_role("button", name="Update").click()
    failed_with(admin, "Downloading Firmware", "Failed to start firmware download (HTTP 431)")
    assert started["downloads"] == 1


def test_no_page_errors(webui):
    assert webui.errors == []
