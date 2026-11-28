"""Made-up smoke detectors and alarm lines. The suite never uses the IDs of a real installation.

Device IDs 900200 - 900299 and the alarm line below are reserved for tests: a run starts only if the
device under test has none of them, and the final check makes sure none is left.
"""

TEST_LINE = 0x7E57A1A0  # 2119672224
TEST_DEVICE_IDS = range(900200, 900300)

# Model numbers as the REST API uses them
SD_GENIUS_PLUS_X = 3
RM_FM_BASIS_X = 4
RM_FM_PRO_X = 5


def is_test_device(device_id):
    return device_id in TEST_DEVICE_IDS


def detector(device_id, location, radio_model=RM_FM_PRO_X, line_id=TEST_LINE):
    """A manually registered smoke detector with a radio module on the made-up alarm line."""
    assert is_test_device(device_id)
    return {
        "id": device_id, "location": location, "isAlarming": False, "registration": 2,
        "smokeDetector": {"model": SD_GENIUS_PLUS_X, "sn": device_id + 80000000,
                          "productionDate": "2022-01-15T00:00:00.000Z"},
        "radioModule": {"model": radio_model, "sn": device_id + 70000000, "lineId": line_id},
    }


def alarm_line(name="Regression test line", line_id=TEST_LINE):
    """A manually added alarm line (acquisition 2)."""
    return {"id": line_id, "name": name, "created": "2026-01-01T00:00:00Z", "acquisition": 2}
