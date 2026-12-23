"""The PDF report of the smoke detector list: generated without an error, the overview page with the report
settings and the summary, a page per smoke detector, the footer.

The footer names the gateway by its host name. The report takes it from the WiFi status - it must not ask for
the WiFi settings, which hold the WiFi passwords: such a request is cut off here and makes a test fail.
Made-up detectors and report settings; the report settings are put back.
"""
import re
import time

import pypdf
import pytest

from bench import testdata
from bench.cleanup import remove_test_data
from bench.webui import ROWS

pytestmark = pytest.mark.ui

ONE, TWO = 900289, 900291
LOCATIONS = {ONE: "Regression Report One", TWO: "Regression Report Two"}
REPORT = {"propertyName": "Regression Property", "propertyAddress": "Line one\nLine two",
          "customerName": "Regression Customer Größe Łódź"}  # letters beyond ASCII: the fonts are a reduced set


@pytest.fixture(scope="module")
def made_up(webui, dev_gg, ha_or_none):
    found = dev_gg.get("/rest/report-settings")
    dev_gg.post("/rest/report-settings", REPORT)
    one = testdata.read_out_detector(ONE, LOCATIONS[ONE], testdata.RM_FM_PRO_X, testdata.TEST_LINE, "A", 1)
    one["readoutTime"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    dev_gg.put_device(one)
    time.sleep(1)
    dev_gg.put_device(testdata.detector(TWO, LOCATIONS[TWO], radio_model=testdata.RM_FM_BASIS_X))
    time.sleep(2)
    yield
    webui.close()
    dev_gg.post("/rest/report-settings", found)
    remove_test_data(dev_gg, ha_or_none, list(LOCATIONS.values()))


@pytest.fixture(scope="module")
def report(webui, admin, dev_gg, made_up, tmp_path_factory):
    """The PDF as the browser downloads it: (file name, text of each page, requests for the WiFi settings)."""
    asked = []

    def wifi_settings(route):
        asked.append(route.request.url)
        route.abort()  # the suite never lets the WiFi settings reach a browser it drives

    admin.route("**/rest/wifiSettings", wifi_settings)
    try:
        webui.goto(admin, "/gateway/smoke-detectors", ROWS)
        with admin.expect_download(timeout=120000) as download:
            admin.locator("button[aria-label='Generate PDF report']").click()
        path = tmp_path_factory.mktemp("report") / "report.pdf"
        download.value.save_as(path)
        name = download.value.suggested_filename
    finally:
        admin.unroute("**/rest/wifiSettings")
    pages = [" ".join((page.extract_text() or "").split()) for page in pypdf.PdfReader(path).pages]
    return name, pages, asked


def test_report_is_downloaded(report):
    name, pages, asked = report
    assert re.fullmatch(r"smoke-detector-report-\d{4}-\d{2}-\d{2}\.pdf", name)


def test_report_does_not_fetch_the_wifi_settings(report):
    """They hold the WiFi passwords; the host name is all the report needs."""
    _, _, asked = report
    assert asked == []


def test_one_page_per_detector_after_the_overview(report, dev_gg):
    _, pages, _ = report
    devices = dev_gg.devices()
    assert len(pages) == 1 + len(devices)
    for i, device in enumerate(devices):
        page = pages[1 + i]
        assert device["location"] in page and "Smoke Detector %d of %d" % (i + 1, len(devices)) in page
        assert "SN %d" % device["smokeDetector"]["sn"] in page


def test_fonts_are_the_reduced_ones(dev_gg):
    """The fonts of pdfmake itself (854 KB, 467 KB compressed) no longer fit next to the rest of the firmware."""
    fonts = dev_gg.request("GET", "/pdf/vfs_fonts.js")
    assert fonts.status_code == 200
    assert 100_000 < len(fonts.content) < 450_000
    for style in ("Roboto-Regular.ttf", "Roboto-Medium.ttf", "Roboto-Italic.ttf", "Roboto-MediumItalic.ttf"):
        assert style in fonts.text, style


def test_overview_carries_the_report_settings_and_the_summary(report, dev_gg):
    _, pages, _ = report
    overview = pages[0]
    assert "Smoke Detector Report" in overview
    for expected in ("Property Regression Property", "Customer " + REPORT["customerName"], "Line one", "Line two"):
        assert expected in overview, expected
    devices = dev_gg.devices()
    assert "%d devices" % len(devices) in overview
    unread = sum(1 for d in devices if not d.get("readoutTime"))
    assert "%d without readout" % unread in overview
    for location in LOCATIONS.values():
        assert location in overview


def test_detector_page_shows_the_direct_link(report, dev_gg):
    _, pages, _ = report
    page = next(p for p in pages[1:] if LOCATIONS[ONE] in p)
    assert "Direct Link" in page and "Not range-tested yet" in page
    assert "Readout Findings" in page and "Alarm Line" in page


def test_footer_names_gateway_firmware_and_page(report, dev_gg):
    _, pages, _ = report
    version = dev_gg.system_status()["firmware_version"]
    hostname = dev_gg.get("/rest/wifiStatus")["hostname"]
    assert hostname, "the WiFi status names the host"
    for number, page in enumerate(pages, 1):
        assert "Generated by %s · v%s" % (hostname, version) in page
        assert "Page %d / %d" % (number, len(pages)) in page


def test_no_page_errors(webui):
    assert webui.errors == []
