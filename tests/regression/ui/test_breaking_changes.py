"""Breaking changes are shown before a firmware update, and have to be confirmed.

Release notes name a breaking change in a block of its own (a GitHub alert of the kind CAUTION). The gateway
hands these blocks out with the list of releases (device/test_system_endpoints.py); here the page gets made-up
lists and must show the right ones: those of the chosen release and of every release the update skips - not
those of the installed release, of older ones or of pre-releases in between. Each breaking change is a section
that opens and closes, one open at a time and the first one at the start. The update starts only after the
switch "I have read the breaking changes", and the switch works only once every section was open. Nothing
reaches GitHub, and no download or upload reaches Dev-GG.
"""
import json

import pytest

pytestmark = pytest.mark.ui

INSTALLED, TARGET = "1.6.2", "gg-v1_0"
DIALOG = "[data-testid='breaking-changes']"
CONFIRM = "[role='dialog']:has-text('Confirm')"
# Each corner and the centre of the element belong to it and lie inside the window
SHOWN_IN_FULL = """el => { const b = el.getBoundingClientRect();
    return [[b.left+2,b.top+2],[b.right-2,b.top+2],[b.left+2,b.bottom-2],[b.right-2,b.bottom-2],
            [(b.left+b.right)/2,(b.top+b.bottom)/2]].every(([x,y]) => {
        const hit = document.elementFromPoint(x,y); return !!hit && el.contains(hit); }); }"""

NINE = ("**Setting X was removed.** Use `setting_y` *instead* (not sub_device_id or a*b*c), see the "
        "[docs](https://example.org/docs?a=1&b=2).\n\n- first thing to do\n- second thing\n  that goes on")
EIGHT_A = "**Devices are created anew in Home Assistant.**\nTheir entity IDs may change."
EIGHT_B = "No short form here, and <img src=x onerror=\"window.hacked=1\"> stays text."


def release(tag, breaking=(), prerelease=False, targets=(TARGET,)):
    return {"tag_name": tag, "name": "Release " + tag, "html_url": "https://example.org/releases/" + tag,
            "published_at": "2026-12-01T10:00:00Z", "prerelease": prerelease, "breaking": list(breaking),
            "assets": [{"name": "GeniusGateway_%s_%s.bin" % (target, tag.replace(".", "-")),
                        "browser_download_url": "https://example.org/dl/%s/%s.bin" % (tag, target)}
                       for target in targets]}


RELEASES = [
    release("v2.0.0-beta.1", ["**Only in the beta.**"], prerelease=True),
    release("v1.9.0", [NINE], targets=(TARGET, "other-board")),
    release("v1.8.5-rc.1", ["**Only in the candidate.**"], prerelease=True),
    release("v1.8.0", [EIGHT_A, EIGHT_B]),
    release("v1.7.0"),
    release("v1.6.2", ["**Installed already.**"]),
    release("v1.6.0", ["**Long ago.**"]),
]
LATEST = {"success": True, "tag_name": "1.9.0", "version": "1.9.0", "current_version": INSTALLED,
          "download_url": "https://example.org/dl/v1.9.0/%s.bin" % TARGET, "build_target": TARGET,
          "update_available": True}


def open_update_page(webui, page, releases=RELEASES, list_fails=False):
    """The Firmware Update page with a made-up release list. Returns what the page tried to start."""
    started = {"downloads": [], "uploads": 0}

    def releases_of_the_gateway(route):
        if "all=true" not in route.request.url:
            return route.fulfill(json=LATEST)
        if list_fails:
            return route.fulfill(json={"success": False, "error_code": "unreachable", "error": "made up"})
        route.fulfill(json={"build_target": TARGET, "releases": releases})

    def download(route):
        started["downloads"].append(json.loads(route.request.post_data)["download_url"])
        route.fulfill(json={})

    def upload(route):
        started["uploads"] += 1
        route.fulfill(status=400, json={})

    page.unroute_all()
    page.route("**/rest/github-release*", releases_of_the_gateway)
    page.route("**/rest/downloadUpdate", download)
    page.route("**/rest/uploadFirmware", upload)
    webui.goto(page, "/system/update", "text=Github Firmware Manager", settle=1500)
    if not list_fails:
        page.wait_for_selector("a[href$='/v1.6.0']", timeout=20000)
    page.wait_for_timeout(800)
    return started


def row(page, tag):
    return page.locator("div.grid.items-center", has=page.locator("a.font-semibold[href$='/%s']" % tag))


def shown(page):
    """What the dialog lists: [(release, [heading of each change, with its text if it is open])]."""
    return page.evaluate("""() => [...document.querySelectorAll("[data-testid='breaking-release']")].map(r =>
        [r.dataset.release, [...r.querySelectorAll("[data-testid='breaking-change']")].map(c =>
            c.innerText.replace(/\\s+/g, ' ').trim())])""")


def sections(page):
    """The sections of the dialog in their order: [(open, was open once)]."""
    return [tuple(pair) for pair in page.evaluate(
        """() => [...document.querySelectorAll("[data-testid='breaking-change']")].map(c =>
            [c.dataset.open === 'true', c.dataset.seen === 'true'])""")]


def open_section(dialog, index):
    dialog.locator("[data-testid='breaking-change-title']").nth(index).click()
    dialog.page.wait_for_timeout(500)  # (the section slides open)


def open_every_section(dialog):
    for index, (_, seen) in enumerate(sections(dialog.page)):
        if not seen:
            open_section(dialog, index)


def close_dialogs(page):
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(1500)


def test_releases_with_breaking_changes_carry_an_icon_that_leads_to_the_release_notes(webui, admin):
    open_update_page(webui, admin)
    marked = {}
    for item in RELEASES:
        icon = row(admin, item["tag_name"]).locator("[data-testid='breaking-icon']")
        marked[item["tag_name"]] = icon.count()
        if item["breaking"]:
            assert icon.get_attribute("href") == item["html_url"], item["tag_name"]
            assert icon.get_attribute("target") == "_blank"
            assert "release notes" in icon.get_attribute("title")
    assert marked == {item["tag_name"]: 1 if item["breaking"] else 0 for item in RELEASES}


def test_update_shows_the_breaking_changes_of_the_release_and_of_those_it_skips(webui, admin):
    started = open_update_page(webui, admin)
    row(admin, "v1.9.0").locator("button.btn-circle").click()
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=10000)
    admin.wait_for_timeout(500)
    listed = shown(admin)
    assert [tag for tag, _ in listed] == ["v1.8.0", "v1.9.0"], \
        "oldest first; not the installed release, older ones or pre-releases in between"
    assert [len(changes) for _, changes in listed] == [2, 1]
    intro = " ".join(dialog.locator("[data-testid='breaking-intro']").inner_text().split())
    assert "from v%s to v1.9.0" % INSTALLED in intro
    assert dialog.locator("section[data-release='v1.8.0'] a").first.get_attribute("href").endswith("/v1.8.0")

    # one section is open at a time, the first one at the start; the switch waits for all of them
    read, unseen = dialog.locator("[data-testid='breaking-read']"), dialog.locator("[data-testid='breaking-unseen']")
    assert sections(admin) == [(True, True), (False, False), (False, False)]
    assert dialog.locator("[data-testid='breaking-change-text']").count() == 1
    assert "Their entity IDs may change." in listed[0][1][0] and "first thing to do" not in listed[1][1][0]
    assert read.is_disabled() and unseen.inner_text().strip() == "2 of 3 not opened yet"
    open_section(dialog, 2)
    assert sections(admin) == [(False, True), (False, False), (True, True)], "opening one closes the other"
    assert read.is_disabled() and unseen.inner_text().strip() == "1 of 3 not opened yet"

    # the notes are shown as what they are: bold short form, code, italics, link, list - and never as HTML
    nine = dialog.locator("section[data-release='v1.9.0'] [data-testid='breaking-change']")
    assert nine.locator("[data-testid='breaking-change-title']").inner_text().strip() == "Setting X was removed."
    assert nine.locator("code").inner_text() == "setting_y"
    assert nine.locator("em").all_inner_texts() == ["instead"], "italics around whole words only"
    assert "sub_device_id or a*b*c" in nine.inner_text()
    link = nine.locator("a")
    assert (link.get_attribute("href"), link.get_attribute("target")) == ("https://example.org/docs?a=1&b=2", "_blank")
    assert [" ".join(t.split()) for t in nine.locator("li").all_inner_texts()] == \
        ["first thing to do", "second thing that goes on"]
    # a change without a short form is headed by its first line
    assert "<img src=x" in listed[0][1][1]
    open_section(dialog, 1)
    assert sections(admin) == [(False, True), (True, True), (False, True)]
    text = dialog.locator("[data-testid='breaking-change-text']").inner_text()
    assert dialog.locator("img").count() == 0 and "<img src=x" in text, "HTML in the notes stays text"
    assert admin.evaluate("() => window.hacked") is None
    open_section(dialog, 1)
    assert sections(admin) == [(False, True), (False, True), (False, True)], "a click on the open one closes it"

    update = dialog.locator("[data-testid='breaking-update']")
    assert update.is_disabled(), "not before the changes are confirmed as read"
    assert started["downloads"] == []
    assert read.is_enabled() and not unseen.is_visible(), "every section was open"
    read.click()
    assert update.is_enabled()
    update.click()
    admin.wait_for_selector("text=Downloading Firmware", timeout=10000)
    assert started["downloads"] == ["https://example.org/dl/v1.9.0/%s.bin" % TARGET]
    close_dialogs(admin)


def test_abort_starts_nothing(webui, admin):
    started = open_update_page(webui, admin)
    row(admin, "v1.8.0").locator("button.btn-circle").click()
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=10000)
    assert [tag for tag, _ in shown(admin)] == ["v1.8.0"]
    dialog.get_by_role("button", name="Abort").click()
    dialog.wait_for(state="detached", timeout=10000)
    assert started["downloads"] == []


@pytest.mark.parametrize("tag, why", [("v1.7.0", "no breaking change up to it"),
                                      ("v1.6.0", "going back brings none")],
                         ids=["update without breaking changes", "older release"])
def test_without_breaking_changes_the_question_is_the_one_of_before(webui, admin, tag, why):
    started = open_update_page(webui, admin)
    row(admin, tag).locator("button.btn-circle").click()
    confirm = admin.locator(CONFIRM)
    confirm.wait_for(state="visible", timeout=10000)
    assert admin.locator(DIALOG).count() == 0, why
    assert "overwrite the existing firmware" in confirm.inner_text()
    confirm.get_by_role("button", name="Abort").click()
    confirm.wait_for(state="detached", timeout=10000)
    assert started["downloads"] == []


def test_firmware_for_another_board_keeps_its_warning(webui, admin):
    started = open_update_page(webui, admin)
    admin.locator("label:has-text('Hide incompatible build targets') input").click()
    admin.wait_for_timeout(800)
    row(admin, "v1.9.0").filter(has_text="other-board").locator("button.btn-circle").click()
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=10000)
    assert "different hardware target" in dialog.locator("[data-testid='breaking-incompatible']").inner_text()
    update = dialog.locator("[data-testid='breaking-update']")
    assert update.inner_text().strip() == "Update anyway" and update.is_disabled()
    dialog.get_by_role("button", name="Abort").click()
    assert started["downloads"] == []


def test_the_update_button_of_the_header_asks_the_same(webui, admin):
    started = open_update_page(webui, admin)
    admin.locator("button[data-tip^='Update to version']").click()
    dialog = admin.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=15000)
    assert [(tag, len(changes)) for tag, changes in shown(admin)] == [("v1.8.0", 2), ("v1.9.0", 1)]
    update = dialog.locator("[data-testid='breaking-update']")
    assert update.is_disabled()
    open_every_section(dialog)
    dialog.locator("[data-testid='breaking-read']").click()
    update.click()
    admin.wait_for_selector("text=Downloading Firmware", timeout=10000)
    assert started["downloads"] == [LATEST["download_url"]]
    close_dialogs(admin)


def test_the_header_says_so_if_the_release_notes_could_not_be_checked(webui, admin):
    started = open_update_page(webui, admin, list_fails=True)
    admin.locator("button[data-tip^='Update to version']").click()
    confirm = admin.locator(CONFIRM)
    confirm.wait_for(state="visible", timeout=15000)
    text = " ".join(confirm.inner_text().split())
    assert "could not be checked for breaking changes" in text and "Read them before you update" in text
    confirm.get_by_role("button", name="Abort").click()
    assert started["downloads"] == []


def test_a_firmware_file_is_uploaded_with_the_warning_that_nothing_is_checked(webui, admin):
    started = open_update_page(webui, admin)
    admin.locator("input[type='file']").set_input_files(
        {"name": "firmware.bin", "mimeType": "application/octet-stream", "buffer": b"\xe9" + b"\0" * 63})
    confirm = admin.locator(CONFIRM)
    confirm.wait_for(state="visible", timeout=10000)
    text = " ".join(confirm.inner_text().split())
    assert "Breaking changes are not checked for an uploaded file" in text
    assert "GitHub Firmware Manager" in text and "every version you skip" in text
    confirm.get_by_role("button", name="Abort").click()
    confirm.wait_for(state="detached", timeout=10000)
    assert started["uploads"] == 0 and started["downloads"] == []


def test_the_dialog_fits_a_phone(webui, admin_credentials):
    page = webui.sign_in(*admin_credentials, width=390, height=700)
    long_list = [release("v1.9.0", [NINE] * 4), release("v1.8.0", [EIGHT_A, EIGHT_B, NINE])] + RELEASES[4:]
    started = open_update_page(webui, page, releases=long_list)
    row(page, "v1.9.0").locator("button.btn-circle").click()
    dialog = page.locator(DIALOG)
    dialog.wait_for(state="visible", timeout=10000)
    page.wait_for_timeout(7000)  # the notices of the page load lie over the lower edge for some seconds
    box = dialog.locator("> div").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 390 and box["y"] >= 0 and box["y"] + box["height"] <= 700
    update, read = dialog.locator("[data-testid='breaking-update']"), dialog.locator("[data-testid='breaking-read']")
    # (the switch has round corners: its centre is asked for)
    assert read.evaluate("""el => { const b = el.getBoundingClientRect();
        return el.contains(document.elementFromPoint((b.left + b.right) / 2, (b.top + b.bottom) / 2)); }"""), \
        "the switch stays in view below the list"
    open_every_section(dialog)
    assert sections(page)[-1] == (True, True)
    read.click()  # (a disabled button takes no pointer: looked at once it is enabled)
    assert update.is_enabled() and update.evaluate(SHOWN_IN_FULL), "and so do the buttons"
    past_the_edge = dialog.evaluate("""d => [...d.querySelectorAll('p, li, a, code, h3, span')].filter(e => {
        const b = e.getBoundingClientRect(); return b.width > 0 && b.right > 391; }).map(e => e.innerText.slice(0, 40))""")
    assert past_the_edge == [], "the long texts wrap"
    last = dialog.locator("[data-testid='breaking-change']").last
    last.scroll_into_view_if_needed()
    assert last.evaluate(SHOWN_IN_FULL) or last.bounding_box()["height"] > 300, "the list scrolls inside the dialog"
    dialog.get_by_role("button", name="Abort").click()
    assert started["downloads"] == []


def test_no_page_errors(webui):
    assert webui.errors == []
