"""The Log page (System > Log): the lines of the gateway live, filters, and the log settings.

The page is used as an administrator and as the non-admin user use it. Lines are provoked with requests the
HTTP server logs at debug level. The log settings of Dev-GG are put back as found.
"""
import re
import time

import pytest

from bench.events import EventStream

pytestmark = pytest.mark.ui

SETTINGS = "/rest/logSettings"
STATUS = "/rest/log/status"
FILE = "/rest/log/file"
INFO, DEBUG = 3, 4
LINES = "[data-testid=log-lines]"
ROWS = LINES + " div[data-level]"


def writable(settings):
    return {k: v for k, v in settings.items() if k != "max_level"}


@pytest.fixture
def log_settings(dev_gg):
    found = dev_gg.get(SETTINGS)

    def change(**values):
        dev_gg.post(SETTINGS, dict(writable(dev_gg.get(SETTINGS)), **values))

    try:
        yield change
    finally:
        dev_gg.post(SETTINGS, writable(found))
        assert dev_gg.get(SETTINGS) == found


def provoke(dev_gg, marker):
    dev_gg.request("GET", "/rest/features", params={"gg-test": marker})


def warn(dev_gg, marker):
    """A line at warning level with `marker` in it: a client subscribes to an event that does not exist.
    (And a line at info level: that the client connected.)"""
    with EventStream(dev_gg, "gg-test-" + marker):
        time.sleep(0.5)


def show_up_to(page, level):
    """Choose the level in "Show up to": the page starts at Info."""
    page.locator("[data-testid=log-show-level]").select_option(str(level))


def shown(page, text):
    return page.locator(ROWS, has_text=text)


def test_menu_has_the_log_for_every_user(webui, admin, guest):
    for page in (admin, guest):
        webui.goto(page, "/system/status", "ul.menu")
        assert page.locator("a[href='/system/log']").count() == 1


def test_lines_held_by_the_gateway_are_shown_and_new_ones_follow(webui, admin, dev_gg, log_settings):
    # At info level: at debug level the HTTP server logs about a hundred lines per request, and the requests
    # that load the page push everything older out of the buffer of the gateway
    log_settings(level=INFO)
    warn(dev_gg, "ui-before-open")
    time.sleep(1)
    webui.goto(admin, "/system/log", LINES)
    shown(admin, "ui-before-open").first.wait_for(timeout=15000)
    assert shown(admin, "ui-before-open").first.get_attribute("data-level") == "2"
    assert admin.locator("[data-testid=log-show-level]").input_value() == str(INFO), "the page starts at Info"

    log_settings(level=DEBUG)
    provoke(dev_gg, "ui-while-open")
    admin.wait_for_timeout(2000)
    assert shown(admin, "ui-while-open").count() == 0, "a debug line is shown although the page shows up to Info"
    show_up_to(admin, DEBUG)
    shown(admin, "ui-while-open").first.wait_for(timeout=15000)  # no reload: it came as an event
    row = shown(admin, "ui-while-open").first
    assert row.get_attribute("data-level") == str(DEBUG)
    assert re.match(r"^\d\d:\d\d:\d\d\.\d{3}\s+D\s+httpd", row.inner_text()), row.inner_text()

    # No line twice: what came over HTTP and what came as an event are joined by their numbers
    texts = admin.locator(ROWS).all_inner_texts()
    marked = [t for t in texts if "ui-before-open" in t or "ui-while-open" in t]
    assert len(marked) == len(set(marked)), "a line is shown twice"


def test_at_debug_level_the_page_reads_the_log_once_and_then_asks_for_nothing(webui, admin, dev_gg, log_settings):
    """At debug level the HTTP server logs about eighty lines per request: a page that asks the gateway for
    something every few seconds fills the log it shows. And fetching the lines takes seconds then, with events
    waiting meanwhile - the page took those for a restart of the gateway and started over, again and again."""
    log_settings(level=DEBUG)
    asked = []

    def note(request):
        if "/rest/" in request.url:
            asked.append(request.url.split("/rest/", 1)[1])

    admin.on("request", note)
    try:
        webui.goto(admin, "/system/log", LINES)
        show_up_to(admin, DEBUG)
        for _ in range(5):
            provoke(dev_gg, "ui-read-once")
            admin.wait_for_timeout(1000)
        shown(admin, "ui-read-once").first.wait_for(timeout=15000)
        assert asked.count("log?after=0") == 1, "the page read the log from the start again: %s" % asked
        assert admin.get_by_text("The gateway restarted").count() == 0
        quiet = len(asked)
        admin.wait_for_timeout(10000)
        assert asked[quiet:] == [], "the open page asks the gateway for something"
    finally:
        admin.remove_listener("request", note)


def test_filters_change_what_is_shown_only(webui, admin, dev_gg, log_settings):
    log_settings(level=DEBUG)
    webui.goto(admin, "/system/log", LINES)
    show_up_to(admin, 5)
    provoke(dev_gg, "ui-filter-me")
    shown(admin, "ui-filter-me").first.wait_for(timeout=15000)
    everything = admin.locator(ROWS).count()

    admin.locator("[data-testid=log-filter]").fill("ui-filter-me")
    admin.wait_for_function("sel => document.querySelectorAll(sel).length > 0 && [...document.querySelectorAll(sel)]"
                            ".every(row => row.innerText.includes('ui-filter-me'))", arg=ROWS, timeout=5000)
    assert "hidden by the filter" in admin.locator("[data-testid=log-count]").inner_text()
    admin.locator("[data-testid=log-filter]").fill("")

    admin.locator("[data-testid=log-show-level]").select_option(str(INFO))
    admin.wait_for_function("sel => [...document.querySelectorAll(sel)].every(row => Number(row.dataset.level) <= 3)",
                            arg=ROWS, timeout=5000)
    admin.locator("[data-testid=log-show-level]").select_option("5")
    admin.wait_for_function("([sel, n]) => document.querySelectorAll(sel).length >= n", arg=[ROWS, everything],
                            timeout=5000)

    with admin.expect_download(timeout=10000) as download:
        admin.locator("[data-testid=log-download]").click()
    text = open(download.value.path(), encoding="utf-8").read()
    assert "ui-filter-me" in text
    assert all(re.match(r"^([EWIDV] \(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}\) |--- )", line)
               for line in text.splitlines())

    admin.locator("[data-testid=log-clear]").click()
    assert admin.locator(ROWS).count() == 0
    assert dev_gg.get("/rest/log")["lines"], "clearing the view removed the lines of the gateway"


def test_a_guest_reads_up_to_the_guest_level_and_has_no_settings(webui, guest, dev_gg, log_settings):
    log_settings(level=DEBUG, guest_level=INFO)
    webui.goto(guest, "/system/log", LINES)
    provoke(dev_gg, "ui-not-for-guests")
    warn(dev_gg, "ui-for-guests")  # a warning and an info line: lines the guest gets
    guest.wait_for_function("sel => document.querySelectorAll(sel).length > 0", arg=ROWS, timeout=20000)
    time.sleep(2)
    levels = guest.locator(ROWS).evaluate_all("rows => rows.map(row => Number(row.dataset.level))")
    assert levels and max(levels) <= INFO, "a guest sees lines above the guest level"
    assert shown(guest, "ui-not-for-guests").count() == 0
    assert guest.locator("[data-testid=log-settings-save]").count() == 0, "a guest has the log settings"
    assert guest.locator("[data-testid=log-show-level] option").all_inner_texts() == ["Error", "Warning", "Info"]
    assert guest.locator("[data-testid=log-show-level]").input_value() == str(INFO), \
        "the filter starts at Info - or at the highest level the guest gets, if that is lower"

    log_settings(guest_level=0)
    webui.goto(guest, "/system/log", "[data-testid=log-not-allowed]")
    assert guest.locator(ROWS).count() == 0


def test_settings_are_saved_from_the_page(webui, admin, dev_gg, log_settings):
    # no syslog server set, whatever Dev-GG holds: the page asks for one further down
    log_settings(level=INFO, serial_level=INFO, syslog_level=0, syslog_host="", guest_level=INFO)
    webui.goto(admin, "/system/log", "[data-testid=log-settings-save]")
    save = admin.locator("[data-testid=log-settings-save]")
    assert save.is_disabled(), "nothing changed yet"
    for output in ("serial_level", "file_level", "syslog_level"):
        assert admin.locator(f"[data-testid=log-{output}] option").all_inner_texts() == [
            "Off", "Error", "Warning", "Info", "Debug", "Verbose"], f"{output}: every level of the build, and off"

    admin.locator("[data-testid=log-level]").select_option(str(DEBUG))
    admin.locator("[data-testid=log-serial_level]").select_option("2")
    with admin.expect_response(lambda r: r.url.endswith(SETTINGS) and r.request.method == "POST", timeout=15000) as answer:
        save.click()
    assert answer.value.status == 200
    saved = dev_gg.get(SETTINGS)
    assert (saved["level"], saved["serial_level"]) == (DEBUG, 2)
    admin.wait_for_function("() => document.querySelector('[data-testid=log-settings-save]').disabled", timeout=5000)

    # An output above the log level gets no more than the log level: said next to it
    admin.locator("[data-testid=log-level]").select_option("1")
    admin.get_by_text("Limited to Error by the Log Level").first.wait_for(timeout=5000)
    admin.locator("[data-testid=log-level]").select_option(str(DEBUG))

    # Verbose brings more lines of the gateway application only: said below the level
    hint = admin.locator("[data-testid=log-verbose-hint]")
    assert hint.count() == 0
    if dev_gg.get(SETTINGS)["max_level"] >= 5:
        admin.locator("[data-testid=log-level]").select_option("5")
        hint.wait_for(timeout=5000)
        assert "the libraries log up to Debug" in hint.inner_text()
        admin.locator("[data-testid=log-level]").select_option(str(DEBUG))
        hint.wait_for(state="detached", timeout=5000)

    # A syslog server needs an address
    admin.locator("[data-testid=log-syslog_level]").select_option(str(INFO))
    admin.locator("[data-testid=log-syslog-host]").wait_for(timeout=5000)
    assert save.is_disabled(), "saved without a server"
    admin.locator("[data-testid=log-syslog-host]").fill("192.0.2.1")
    assert save.is_enabled()
    admin.locator("[data-testid=log-syslog_level]").select_option("0")


def test_stored_log_tells_its_errors_and_warnings(webui, admin, dev_gg, log_settings):
    """Flash Memory: nothing below the level while no log is stored. With a stored log the block tells how
    many errors and warnings it holds and since when, next to the download and the delete button. A count
    fills its icon with colour; without one the icon stays an outline."""
    if dev_gg.get(STATUS)["file"]["files"]:
        pytest.skip("Dev-GG holds log files and this test deletes all of them - delete them yourself "
                    "(System > Log) to have it run")
    row = admin.locator("[data-testid=log-file-status]")

    def text_of(part):
        return " ".join(admin.locator(f"[data-testid=log-file-{part}]").inner_text().split())

    def icon_of(part):
        return admin.locator(f"[data-testid=log-file-{part}] svg path").first.evaluate(
            "path => [getComputedStyle(path).fill, getComputedStyle(path).stroke]")

    try:
        log_settings(level=INFO, file_level=INFO)
        webui.goto(admin, "/system/log", "[data-testid=log-settings-save]")
        assert row.count() == 0, "no log is stored yet"

        warn(dev_gg, "stored")
        row.wait_for(timeout=40000)
        end = time.time() + 30
        while True:
            stored = dev_gg.get(STATUS)["file"]
            wanted = ("%d error%s" % (stored["errors"], "" if stored["errors"] == 1 else "s"),
                      "%d warning%s" % (stored["warnings"], "" if stored["warnings"] == 1 else "s"))
            if stored["warnings"] > 0 and (text_of("errors"), text_of("warnings")) == wanted:
                break
            assert time.time() < end, "the page shows %r, the gateway holds %r" % (
                (text_of("errors"), text_of("warnings")), wanted)
            time.sleep(1)
        assert text_of("detail").startswith("since ")
        filled, outline = icon_of("warnings")
        assert filled != "none", "the icon of a count is filled"
        assert (icon_of("errors")[0] == "none") == (stored["errors"] == 0), "no count, no colour"
        admin.emulate_media(color_scheme="dark")
        assert icon_of("warnings")[1] == outline, "the outline of a filled icon is the same dark one in every theme"
        admin.emulate_media(color_scheme="light")
        assert admin.locator("[data-testid=log-file-gauge]").inner_text().strip().endswith("%")
        # On a phone the page is as wide as the screen: the tooltip of the gauge reached out to the right
        size = admin.viewport_size
        admin.set_viewport_size({"width": 390, "height": 800})
        admin.wait_for_timeout(500)
        wider = admin.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        admin.set_viewport_size(size)
        assert wider <= 0, "the page is %d px wider than a phone screen" % wider
        assert not re.search(r"\d\s*(B|KB|MB|bytes|lines|files)\b", row.inner_text()), "sizes and counts of lines are not told"
    finally:
        log_settings(file_level=0)
        assert dev_gg.request("DELETE", FILE).status_code == 200
    row.wait_for(state="detached", timeout=30000)


def test_errors_and_warnings_are_counted_and_a_click_shows_them_only(webui, admin, dev_gg, log_settings):
    """Next to its filters, the Log card tells how many errors and warnings are among the lines the page holds.
    A click on one of the two shows the lines of that level only, a second click - or a level chosen in "Show
    up to" - all of them again. Below the lines: how many of them the list holds and since when."""
    log_settings(level=INFO)
    marker = "quick%d" % (time.time() % 100000)
    webui.goto(admin, "/system/log", LINES)
    admin.locator("[data-testid=log-clear]").click()  # only what comes from here on: the page draws all of it
    warn(dev_gg, marker)
    shown(admin, marker).first.wait_for(timeout=15000)

    def rows(level=None):
        return admin.locator(ROWS if level is None else LINES + f" div[data-level='{level}']").count()

    def told(name):
        return " ".join(admin.locator(f"[data-testid=log-only-{name}]").inner_text().split())

    warnings = admin.locator("[data-testid=log-only-warnings]")
    errors = admin.locator("[data-testid=log-only-errors]")
    admin.wait_for_timeout(1500)  # the lines of the client that subscribed are all there
    count = rows(2)
    assert count >= 1
    assert told("warnings") == "%d warning%s" % (count, "" if count == 1 else "s")
    assert told("errors") == "%d error%s" % (rows(1), "" if rows(1) == 1 else "s")
    assert errors.is_disabled() == (rows(1) == 0), "nothing to show: nothing to click"
    lines = admin.locator(LINES).bounding_box()
    for above in (warnings, errors):
        assert above.bounding_box()["y"] < lines["y"], "the counts are filters: with the other filters, above the lines"
    assert admin.locator("[data-testid=log-count]").bounding_box()["y"] >= lines["y"] + lines["height"]
    border = "button => getComputedStyle(button).borderTopWidth"
    assert warnings.evaluate(border) != "0px", "a count that can be clicked has a frame"
    assert admin.locator(LINES).evaluate(border) != "0px", "the lines have the frame of the fields above them"
    since = admin.locator("[data-testid=log-since]").inner_text()
    assert re.fullmatch(r"since \S.*\d{4}.*\d\d:\d\d.*", since), "the time of the oldest line: %r" % since
    assert admin.locator("[aria-label='About the log']").count() == 1, "why the list does not hold every line"
    fill = "button => getComputedStyle(button.querySelector('svg path')).fill"
    assert warnings.evaluate(fill) != "none", "the icon of a count is filled"
    assert (errors.evaluate(fill) == "none") == (rows(1) == 0), "no count, no colour"
    assert rows() > count, "the client that connected is logged at info"

    warnings.click()
    admin.wait_for_function(f"() => document.querySelectorAll(\"{ROWS}\").length === "
                            f"document.querySelectorAll(\"{LINES} div[data-level='2']\").length", timeout=5000)
    assert warnings.get_attribute("aria-pressed") == "true"
    assert shown(admin, marker).count() == 1
    assert "hidden by the filter" in admin.locator("[data-testid=log-count]").inner_text()
    assert told("warnings").endswith("warning" if rows(2) == 1 else "warnings"), "the count stays"

    warnings.click()
    admin.wait_for_function(f"() => document.querySelectorAll(\"{ROWS}\").length > "
                            f"document.querySelectorAll(\"{LINES} div[data-level='2']\").length", timeout=5000)
    assert warnings.get_attribute("aria-pressed") == "false"

    warnings.click()
    show_up_to(admin, DEBUG)
    assert warnings.get_attribute("aria-pressed") == "false", "a level chosen in the field ends the quick filter"
    assert rows() > rows(2)
