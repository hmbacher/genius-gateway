"""Made-up smoke detectors and alarm lines. The suite never uses the IDs of a real installation.

Device IDs 900200 - 900299 and the alarm lines 0x7E57A1A0 - 0x7E57A1BF are reserved for tests: the
final check makes sure none of them is left on the device under test.
"""

TEST_LINE = 0x7E57A1A0  # 2119672224
TEST_LINES = range(0x7E57A1A0, 0x7E57A1C0)
TEST_DEVICE_IDS = range(900200, 900300)

# Model numbers as the REST API uses them
SD_GENIUS_PLUS_X = 3
RM_FM_BASIS = 1  # old module with rotary switches, no acoustic readout of the line
RM_FM_PRO = 2    # old module with rotary switches
RM_FM_BASIS_X = 4
RM_FM_PRO_X = 5

# lineCodeSource of an alarm line
LINE_AUTOMATIC, LINE_BY_HAND, LINE_FROM_PACKET = 0, 1, 2


def is_test_device(device_id):
    return device_id in TEST_DEVICE_IDS


def is_test_serial(serial):
    """Serial number of the smoke detector or radio module of a made-up detector."""
    return (serial or 0) - 80000000 in TEST_DEVICE_IDS or (serial or 0) - 70000000 in TEST_DEVICE_IDS


def is_made_up(device):
    """A made-up smoke detector - by its ID, or, for one the gateway registered from a radio packet and gave an
    ID of its own, by the serial numbers of its smoke detector or radio module."""
    return (is_test_device(device["id"]) or is_test_serial((device.get("smokeDetector") or {}).get("sn"))
            or is_test_serial((device.get("radioModule") or {}).get("sn")))


def is_test_line(line_id):
    return line_id in TEST_LINES


def line_code(letter, number):
    """'B', 2 -> 0x12, as the REST API stores a line setting."""
    return (ord(letter) - ord("A")) << 4 | number


def detector(device_id, location, radio_model=RM_FM_PRO_X, line_id=TEST_LINE):
    """A manually registered smoke detector with a radio module on a made-up alarm line."""
    assert is_test_device(device_id)
    return {
        "id": device_id, "location": location, "isAlarming": False, "registration": 2,
        "smokeDetector": {"model": SD_GENIUS_PLUS_X, "sn": device_id + 80000000,
                          "productionDate": "2022-01-15T00:00:00.000Z"},
        "radioModule": {"model": radio_model, "sn": device_id + 70000000, "lineId": line_id},
    }


def read_out_detector(device_id, location, radio_model, line_id, letter, number, manual=False):
    """A smoke detector as an acoustic readout registers it, with the rotary position of its radio module
    (`manual`: entered by hand, as for the old modules)."""
    assert is_test_device(device_id)
    radio = {"model": radio_model, "sn": device_id + 70000000, "lineId": line_id,
             "lineCharacter": letter, "lineNumber": number}
    if manual:
        radio["lineManual"] = True
    if radio_model in (RM_FM_BASIS_X, RM_FM_PRO_X):
        radio.update({"radioStateMask": 0, "radioSwitchMask": 0, "radioInterference": 0.0})
    return {
        "id": device_id, "location": location, "isAlarming": False, "registration": 3,
        "readoutTime": "2026-05-04T10:00:00.000Z", "readoutProtocolVersion": 2, "alarms": [],
        "smokeDetector": {"model": SD_GENIUS_PLUS_X, "sn": device_id + 80000000,
                          "productionDate": "2022-01-15T00:00:00.000Z", "lastSelftest": "2026-04-01T06:00:00.000Z",
                          "deinstallationCount": 0, "alarmCountTotal": 0, "alarmCountLast3Months": 0,
                          "hoursInStorageMode": 0, "warrantyFlags": 0, "batteryLowFault": False, "deviceFault": False,
                          "driftState": 0, "dirtForecastNegative": False},
        "radioModule": radio,
    }


def alarm_line(name="Regression test line", line_id=TEST_LINE, source=LINE_AUTOMATIC, code=None):
    """An alarm line as the web interface adds it (taken from a packet: as the gateway adds it)."""
    assert is_test_line(line_id)
    line = {"id": line_id, "name": name, "created": "2026-01-01T00:00:00Z",
            "acquisition": 1 if source == LINE_FROM_PACKET else 2, "lineCodeSource": source}
    if code is not None:
        line["lineCode"] = code
    return line
