"""Export and import of the alarm lines on the Alarm Lines page. An import replaces all lines: the tests only run
while Dev-GG has made-up lines only. The lines found are put back. Nothing is transmitted.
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
def found(webui, dev_gg):
    lines = dev_gg.lines()
    if any(not testdata.is_test_line(line["id"]) for line in lines):
        pytest.skip("Dev-GG has real alarm lines - an import would replace them")
    dev_gg.set_lines([testdata.alarm_line("Regression File One", ONE), testdata.alarm_line("Regression File Two", TWO)])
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


def test_export_writes_the_lines(webui, admin, dev_gg, found, tmp_path_factory):
    open_page(webui, admin)
    with admin.expect_download() as download:
        admin.locator("button[aria-label='Save alarm lines to file']").click()
    path = tmp_path_factory.mktemp("export") / "lines.json"
    download.value.save_as(path)
    assert summary(json.loads(path.read_text(encoding="utf-8"))["lines"]) == summary(dev_gg.lines())


def test_import_replaces_the_lines(webui, admin, dev_gg, found, tmp_path_factory):
    content = {"lines": [testdata.alarm_line("Regression File One renamed", ONE),
                         testdata.alarm_line("Regression File Three", THREE)]}
    open_page(webui, admin)
    load(admin, tmp_path_factory, content)
    admin.get_by_text("Alarm lines imported.").wait_for(timeout=10000)
    assert summary(dev_gg.lines()) == summary(content["lines"]), "TWO is gone, THREE is new"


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
    dialog = admin.locator(DIALOG, has_text="Import failed")
    dialog.wait_for(timeout=10000)
    assert dev_gg.lines() == before


def test_no_page_errors(webui):
    assert webui.errors == []
