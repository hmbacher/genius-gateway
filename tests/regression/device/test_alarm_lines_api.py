"""The alarm line list over REST: the firmware checks what the dialog checks. Up to v1.6.2 it took duplicate IDs,
empty and too long names and unknown acquisitions as sent (HTTP 200). Made-up lines only; the list is put back.

Not tested: more than 100 lines - the made-up range has 32 IDs.
"""
import pytest

from bench import testdata

pytestmark = pytest.mark.device

LINES = "/rest/alarm-lines"
X, Y = 0x7E57A1BD, 0x7E57A1BE


@pytest.fixture
def found(dev_gg):
    lines = dev_gg.lines()
    yield lines
    if dev_gg.lines() != lines:
        dev_gg.set_lines(lines)


def post(dev_gg, found, *lines):
    return dev_gg.request("POST", LINES, json={"lines": found + list(lines)})


INVALID = {
    "duplicate-id": [testdata.alarm_line("Regression one", X), testdata.alarm_line("Regression two", X)],
    "empty-name": [testdata.alarm_line("", X)],
    "101-characters": [testdata.alarm_line("n" * 101, X)],
    "acquisition-99": [dict(testdata.alarm_line("Regression acquisition", X), acquisition=99)],
    "acquisition-minus-1": [dict(testdata.alarm_line("Regression acquisition", X), acquisition=-1)],
}


@pytest.mark.parametrize("case", INVALID)
def test_invalid_list_is_refused(dev_gg, found, case):
    r = post(dev_gg, found, testdata.alarm_line("Regression valid", Y), *INVALID[case])
    assert r.status_code == 400
    assert dev_gg.lines() == found, "nothing changed, not even the valid line"


def test_duplicate_of_a_stored_line_is_refused(dev_gg, found):
    assert post(dev_gg, found, testdata.alarm_line("Regression one", X)).status_code == 200
    stored = dev_gg.lines()
    assert post(dev_gg, stored, testdata.alarm_line("Regression again", X)).status_code == 400
    assert dev_gg.lines() == stored


def test_name_length_counts_characters_not_bytes(dev_gg, found):
    """100 characters with umlauts are more than 100 bytes - the dialog allows them, so does the firmware."""
    name = "ä" * 50 + "n" * 50
    assert post(dev_gg, found, testdata.alarm_line(name, X)).status_code == 200
    assert next(line for line in dev_gg.lines() if line["id"] == X)["name"] == name


def test_reserved_ids_are_left_out(dev_gg, found):
    r = post(dev_gg, found, testdata.alarm_line("Regression valid", X),
             dict(testdata.alarm_line("Regression none", X), id=0))
    assert r.status_code == 200
    assert [line["id"] for line in dev_gg.lines() if line["id"] in (0, X)] == [X]
