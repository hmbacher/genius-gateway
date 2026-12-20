"""Backup and restore of the device under test - checked against a gateway that only exists in memory."""
import copy
import json

from bench import testdata
from bench.snapshot import SETTINGS, backup, differences, gateway_configuration, restore


class FakeGateway:
    """Answers like the REST client of a gateway, keeps everything in memory."""

    def __init__(self, devices, lines):
        self._devices, self._lines = copy.deepcopy(devices), copy.deepcopy(lines)
        self.settings = {path: {"enabled": True} for path in SETTINGS}

    def devices(self):
        return copy.deepcopy(self._devices)

    def lines(self):
        return copy.deepcopy(self._lines)

    def put_device(self, device):
        self._devices = [d for d in self._devices if d["id"] != device["id"]] + [copy.deepcopy(device)]

    def set_lines(self, lines):
        self._lines = copy.deepcopy(lines)

    def get(self, path):
        return copy.deepcopy(self.settings[path])

    def post(self, path, body):
        self.settings[path] = copy.deepcopy(body)


def real_device(device_id, location):
    return {"id": device_id, "location": location, "smokeDetector": {"sn": device_id + 1},
            "radioModule": {"sn": device_id + 2, "lineId": 4711}, "events": [{"type": "added"}]}


def installation():
    return FakeGateway([real_device(101, "Hall"), real_device(102, "Cellar")], [{"id": 4711, "name": "Main", "acquisition": 1}])


def test_backup_is_written_to_a_file(tmp_path):
    gg = installation()
    data, path = backup(gg, str(tmp_path), "dev-gg-aabbcc000001")
    on_disk = json.load(open(path, encoding="utf-8"))
    assert on_disk == data
    assert [d["id"] for d in on_disk["devices"]] == [101, 102]
    assert on_disk["devices"][0]["events"] == [{"type": "added"}], "the complete device, not only its identity"


def test_nothing_to_restore_when_nothing_changed(tmp_path):
    gg = installation()
    data, _ = backup(gg, str(tmp_path), "x")
    assert restore(gg, data) == []


def test_deleted_detectors_are_put_back(tmp_path):
    gg = installation()
    found = gateway_configuration(gg)
    data, _ = backup(gg, str(tmp_path), "x")
    gg._devices = []  # what a test that replaces the whole list does

    done = restore(gg, data)

    assert len(done) == 2
    assert differences(found, gateway_configuration(gg)) == []
    assert gg.devices()[0]["events"] == [{"type": "added"}]


def test_changed_identity_is_put_back(tmp_path):
    gg = installation()
    data, _ = backup(gg, str(tmp_path), "x")
    gg._devices[0]["location"] = "Renamed by a test"
    assert restore(gg, data) == ["smoke detector 101 put back"]
    assert {d["id"]: d["location"] for d in gg.devices()}[101] == "Hall"


def test_missing_alarm_lines_and_settings_are_put_back(tmp_path):
    gg = installation()
    data, _ = backup(gg, str(tmp_path), "x")
    gg._lines = []
    gg.settings[SETTINGS[0]] = {"enabled": False}

    done = restore(gg, data)

    assert "alarm line 4711 put back - it has to be adopted again" in done
    assert "settings %s put back" % SETTINGS[0] in done
    assert gg.lines() == data["lines"] and gg.get(SETTINGS[0]) == {"enabled": True}


def test_alarm_line_that_was_only_heard_is_no_part_of_the_configuration(tmp_path):
    """The gateway lists the lines it hears around it: they come and go with the radio."""
    gg = installation()
    as_found = gateway_configuration(gg)
    gg._lines.append({"id": 4712, "name": "Line 4712", "acquisition": 1, "registered": False})
    assert differences(as_found, gateway_configuration(gg)) == []
    data, _ = backup(gg, str(tmp_path), "x")
    gg._lines = [line for line in gg._lines if line["id"] != 4712]
    assert restore(gg, data) == [], "it is listed again when the gateway hears it"


def test_made_up_test_data_is_never_restored(tmp_path):
    gg = installation()
    gg._devices.append(real_device(900201, "left by an aborted run"))
    gg._lines.append({"id": testdata.TEST_LINE, "name": "left over", "acquisition": 2})
    data, _ = backup(gg, str(tmp_path), "x")
    gg._devices = [d for d in gg._devices if d["id"] != 900201]
    gg._lines = [line for line in gg._lines if line["id"] != testdata.TEST_LINE]
    assert restore(gg, data) == []


def test_what_the_gateway_has_beyond_the_backup_stays(tmp_path):
    gg = installation()
    data, _ = backup(gg, str(tmp_path), "x")
    gg.put_device(real_device(103, "Added by the owner during the run"))
    assert restore(gg, data) == []
    assert len(gg.devices()) == 3
