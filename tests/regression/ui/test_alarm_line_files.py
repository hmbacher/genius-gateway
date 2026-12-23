"""Export and import of the alarm lines on the Alarm Lines page. A file holds the alarm lines of the gateway - the
registered ones - and an import replaces them: the page asks first and names the lines that go and the ones that
will have to be adopted. Lines the gateway only lists (heard, or added and not adopted) are not in the file and
stay through an import - Dev-GG lists the lines of the neighbourhood that way.

The tests only run while every registered line of Dev-GG is a made-up one. Two made-up lines are adopted (the
simulator starts a line test, Dev-GG sends its stop): a file does not make a line one of the gateway, and takes
none away. The lines found are put back.
"""
import json
import time

import pytest

from bench import testdata
from bench.webui import DIALOG

pytestmark = pytest.mark.ui

PAGE = "/gateway/alarm-lines"
ONE, TWO, THREE, FOUR = 0x7E57A1A9, 0x7E57A1AA, 0x7E57A1AB, 0x7E57A1AC  # TWO is only listed


@pytest.fixture(scope="module")
def found(webui, dev_gg, register_lines):
    lines = dev_gg.lines()
    if any(line.get("registered") and not testdata.is_test_line(line["id"]) for line in lines):
        pytest.skip("Dev-GG has real registered alarm lines - an import would replace them")
    register_lines(lines + [testdata.alarm_line("Regression File One", ONE),
                            testdata.alarm_line("Regression File Four", FOUR)])
    dev_gg.set_lines(dev_gg.lines() + [testdata.alarm_line("Regression File Two", TWO)])
    time.sleep(1)
    yield lines
    webui.close()
    dev_gg.set_lines(lines)


def open_page(webui, page):
    webui.goto(page, PAGE, "button[aria-label='Add alarm line']")


def load(page, tmp_path_factory, content):
    path = tmp_path_factory.mktemp("lines") / "lines.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    page.locator("input#upload").set_input_files(str(path))


def summary(lines):
    return [(x["id"], x["name"], x["acquisition"]) for x in lines]


def made_up(dev_gg):
    """The made-up lines of Dev-GG: {id: (name, registered)}."""
    return {x["id"]: (x["name"], x["registered"]) for x in dev_gg.lines() if testdata.is_test_line(x["id"])}


def only_listed(dev_gg):
    """The lines Dev-GG lists without having tests to thank for them: the ones it hears around it."""
    return sorted(x["id"] for x in dev_gg.lines() if not testdata.is_test_line(x["id"]))


def question(page):
    """The dialog that asks before the lines are replaced: (dialog, its text)."""
    dialog = page.locator(DIALOG, has_text="Replace alarm lines?")
    dialog.wait_for(timeout=10000)
    return dialog, " ".join(dialog.inner_text().split())


def test_export_writes_the_lines(webui, admin, dev_gg, found, tmp_path_factory):
    open_page(webui, admin)
    with admin.expect_download() as download:
        admin.locator("button[aria-label='Save alarm lines to file']").click()
    path = tmp_path_factory.mktemp("export") / "lines.json"
    download.value.save_as(path)
    in_file = json.loads(path.read_text(encoding="utf-8"))["lines"]
    assert summary(in_file) == summary([x for x in dev_gg.lines() if x["registered"]])
    assert {ONE, FOUR} <= {x["id"] for x in in_file}
    assert TWO not in {x["id"] for x in in_file}, "a line the gateway only lists is not one of its lines"


REPLACEMENT = {"lines": [testdata.alarm_line("Regression File One renamed", ONE),
                         testdata.alarm_line("Regression File Three", THREE)]}


def test_import_asks_first_and_names_what_goes(webui, admin, dev_gg, found, tmp_path_factory):
    before = dev_gg.lines()
    open_page(webui, admin)
    load(admin, tmp_path_factory, REPLACEMENT)
    dialog, text = question(admin)
    assert "The file holds 2 alarm lines. They replace the 2 alarm lines of the gateway." in text
    assert "Removed - not in the file: Regression File Four (%d)" % FOUR in text
    assert "Renamed: Regression File One \u2192 Regression File One renamed (%d)" % ONE in text
    assert "Not registered - to be adopted before the gateway sends for them: Regression File Three (%d)" % THREE \
        in text, "a line of the file that is not one of the gateway is named"
    assert text.count("Regression File One renamed") == 1, "the registered line of the file is not among them"
    assert "Regression File Two" not in text and "Line " not in text, "lines that are only listed are no subject"
    dialog.get_by_role("button", name="Abort", exact=True).click()
    admin.wait_for_timeout(2000)
    assert dev_gg.lines() == before, "aborted: nothing changed"
    assert admin.get_by_text("Alarm lines imported.").count() == 0


def test_import_replaces_the_lines(webui, admin, dev_gg, found, tmp_path_factory):
    open_page(webui, admin)
    load(admin, tmp_path_factory, REPLACEMENT)
    dialog, _ = question(admin)
    listed = only_listed(dev_gg)
    dialog.get_by_role("button", name="Replace", exact=True).click()
    admin.get_by_text("Alarm lines imported. 1 of them is not registered.").wait_for(timeout=10000)
    assert made_up(dev_gg) == {ONE: ("Regression File One renamed", True), THREE: ("Regression File Three", False),
                               TWO: ("Regression File Two", False)}, \
        "FOUR is gone, THREE is new and not registered, ONE stays a line of the gateway, TWO stays listed"
    assert only_listed(dev_gg) == listed, "and so do the lines the gateway hears"
    admin.locator("[data-testid=not-registered-line][data-line-id='%d']" % THREE).wait_for(timeout=10000)


def test_import_that_removes_nothing_says_so(webui, admin, dev_gg, found, tmp_path_factory):
    content = {"lines": [x for x in dev_gg.lines() if x["registered"]] +
               [testdata.alarm_line("Regression File Four", FOUR)]}
    open_page(webui, admin)
    load(admin, tmp_path_factory, content)
    dialog, text = question(admin)
    assert "The file holds 2 alarm lines. They replace the 1 alarm line of the gateway." in text
    assert "No alarm line of the gateway is removed or renamed." in text
    dialog.get_by_role("button", name="Abort", exact=True).click()


def test_file_without_lines_is_refused(webui, admin, dev_gg, found, tmp_path_factory):
    before = dev_gg.lines()
    open_page(webui, admin)
    load(admin, tmp_path_factory, {"devices": []})
    admin.get_by_text("Invalid alarm lines format.").wait_for(timeout=10000)
    assert dev_gg.lines() == before


def test_file_the_gateway_refuses_changes_nothing(webui, admin, dev_gg, found, tmp_path_factory):
    """The same ID twice: the firmware refuses it (since the checks after v1.6.2), the page says so."""
    before = dev_gg.lines()
    open_page(webui, admin)
    load(admin, tmp_path_factory, {"lines": [testdata.alarm_line("Regression twice", TWO),
                                             testdata.alarm_line("Regression twice again", TWO)]})
    asked, _ = question(admin)
    asked.get_by_role("button", name="Replace", exact=True).click()
    dialog = admin.locator(DIALOG, has_text="Import failed")
    dialog.wait_for(timeout=10000)
    assert dev_gg.lines() == before


def test_import_without_a_registered_line_does_not_ask(webui, admin, dev_gg, found, tmp_path_factory):
    """Nothing can be lost: the file is taken at once. What the gateway only lists stays."""
    dev_gg.set_lines([x for x in dev_gg.lines() if not x["registered"]])
    time.sleep(1)
    listed = only_listed(dev_gg)
    content = {"lines": [testdata.alarm_line("Regression File One", ONE)]}
    open_page(webui, admin)
    load(admin, tmp_path_factory, content)
    admin.get_by_text("Alarm lines imported.").wait_for(timeout=10000)
    assert admin.locator(DIALOG, has_text="Replace alarm lines?").count() == 0
    now = made_up(dev_gg)
    assert now[ONE] == ("Regression File One", False), "the file registers nothing"
    assert set(now) == {ONE, TWO, THREE} and only_listed(dev_gg) == listed


def test_no_page_errors(webui):
    assert webui.errors == []
