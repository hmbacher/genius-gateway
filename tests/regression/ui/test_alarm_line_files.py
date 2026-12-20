"""Export and import of the alarm lines on the Alarm Lines page. An import replaces all lines - the page asks
first and names the lines that go and the ones that will have to be adopted: the tests only run while Dev-GG has
made-up lines only. The lines found are put back. The first made-up line is adopted (the simulator starts a
line test, Dev-GG sends its stop): a file does not make a line one of the gateway, and takes none away.
"""
import json
import time

import pytest

from bench import testdata
from bench.webui import DIALOG

pytestmark = pytest.mark.ui

PAGE = "/gateway/alarm-lines"
ONE, TWO, THREE = 0x7E57A1A9, 0x7E57A1AA, 0x7E57A1AB


@pytest.fixture(scope="module")
def found(webui, dev_gg, register_lines):
    lines = dev_gg.lines()
    if any(not testdata.is_test_line(line["id"]) for line in lines):
        pytest.skip("Dev-GG has real alarm lines - an import would replace them")
    register_lines([testdata.alarm_line("Regression File One", ONE)])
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
    assert summary(json.loads(path.read_text(encoding="utf-8"))["lines"]) == summary(dev_gg.lines())


REPLACEMENT = {"lines": [testdata.alarm_line("Regression File One renamed", ONE),
                         testdata.alarm_line("Regression File Three", THREE)]}


def test_import_asks_first_and_names_what_goes(webui, admin, dev_gg, found, tmp_path_factory):
    before = dev_gg.lines()
    open_page(webui, admin)
    load(admin, tmp_path_factory, REPLACEMENT)
    dialog, text = question(admin)
    assert "The file holds 2 alarm lines. They replace the 2 alarm lines of the gateway." in text
    assert "Removed - not in the file: Regression File Two (%d)" % TWO in text
    assert "Renamed: Regression File One \u2192 Regression File One renamed (%d)" % ONE in text
    assert "Not registered - to be adopted before the gateway sends for them: Regression File Three (%d)" % THREE \
        in text, "a line of the file that is not one of the gateway is named"
    assert text.count("Regression File One renamed") == 1, "the registered line of the file is not among them"
    dialog.get_by_role("button", name="Abort", exact=True).click()
    admin.wait_for_timeout(2000)
    assert dev_gg.lines() == before, "aborted: nothing changed"
    assert admin.get_by_text("Alarm lines imported.").count() == 0


def test_import_replaces_the_lines(webui, admin, dev_gg, found, tmp_path_factory):
    open_page(webui, admin)
    load(admin, tmp_path_factory, REPLACEMENT)
    dialog, _ = question(admin)
    dialog.get_by_role("button", name="Replace", exact=True).click()
    admin.get_by_text("Alarm lines imported.").wait_for(timeout=10000)
    assert summary(dev_gg.lines()) == summary(REPLACEMENT["lines"]), "TWO is gone, THREE is new"
    registered = {x["id"]: x["registered"] for x in dev_gg.lines()}
    assert registered == {ONE: True, THREE: False}, "ONE stays a line of the gateway, the file registers nothing"
    admin.locator("[data-testid=not-registered-line][data-line-id='%d']" % THREE).wait_for(timeout=10000)


def test_import_that_removes_nothing_says_so(webui, admin, dev_gg, found, tmp_path_factory):
    content = {"lines": dev_gg.lines() + [testdata.alarm_line("Regression File Two", TWO)]}
    open_page(webui, admin)
    load(admin, tmp_path_factory, content)
    dialog, text = question(admin)
    assert "The file holds 3 alarm lines. They replace the 2 alarm lines of the gateway." in text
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


def test_import_into_an_empty_list_does_not_ask(webui, admin, dev_gg, found, tmp_path_factory):
    """Nothing can be lost: the file is taken at once."""
    dev_gg.set_lines([])
    time.sleep(1)
    content = {"lines": [testdata.alarm_line("Regression File One", ONE)]}
    open_page(webui, admin)
    load(admin, tmp_path_factory, content)
    admin.get_by_text("Alarm lines imported.").wait_for(timeout=10000)
    assert admin.locator(DIALOG, has_text="Replace alarm lines?").count() == 0
    assert summary(dev_gg.lines()) == summary(content["lines"])


def test_no_page_errors(webui):
    assert webui.errors == []
