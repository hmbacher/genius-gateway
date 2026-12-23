"""The framework's status endpoints say what is true: system status, health and features, the release check
against GitHub, WiFi and time, migrations, the radio, the app version event.

Read only, except the time zone (changed and put back) and a WiFi scan.
"""
import datetime
import os
import re
import time
from urllib.parse import urlparse

import pytest

from bench import github
from bench.env import REPO_ROOT
from bench.events import EventStream

pytestmark = pytest.mark.device

FEATURES = {"security": "FT_SECURITY", "mqtt": "FT_MQTT", "ntp": "FT_NTP", "upload_firmware": "FT_UPLOAD_FIRMWARE",
            "download_firmware": "FT_DOWNLOAD_FIRMWARE", "sleep": "FT_SLEEP", "battery": "FT_BATTERY",
            "analytics": "FT_ANALYTICS", "coredump": "FT_COREDUMP"}


def _version_tuple(version):
    return tuple(int(x) for x in re.match(r"v?(\d+)\.(\d+)\.(\d+)", version).groups())


# -- system status, health, features -----------------------------------------------------------------------


def test_system_status_is_plausible(dev_gg, pytestconfig):
    s = dev_gg.system_status()
    expected = pytestconfig.getoption("--expect-version")
    assert s["firmware_version"] == expected if expected else re.match(r"^\d+\.\d+\.\d+$", s["firmware_version"])
    assert s["used_heap"] + s["free_heap"] == s["total_heap"]
    assert s["min_free_heap"] <= s["free_heap"] and s["max_alloc_heap"] <= s["free_heap"]
    if s["psram_size"]:
        assert s["used_psram"] + s["free_psram"] == s["psram_size"]
    assert s["sketch_size"] < s["free_sketch_space"], "the running image fits the other app partition"
    assert 0 < s["fs_used"] <= s["fs_total"]
    assert s["flash_chip_size"] >= 4 * 1024 * 1024
    assert "ESP32" in s["cpu_type"] and s["cpu_cores"] in (1, 2) and 80 <= s["cpu_freq_mhz"] <= 240
    assert 5 < s["core_temp"] < 95
    time.sleep(2)
    assert dev_gg.system_status()["uptime"] >= s["uptime"] + 1, "uptime goes on"


def test_health_answers_without_login(anonymous_gg):
    assert anonymous_gg.get("/rest/health") == {"up": True}


def test_features_match_the_build(anonymous_gg):
    """The build flags of features.ini (the gateway builds do not override them)."""
    ini = open(os.path.join(REPO_ROOT, "features.ini"), encoding="utf-8").read()
    flags = {m.group(1): m.group(2) == "1" for m in re.finditer(r"-D (FT_\w+)=(\d)", ini)}
    features = anonymous_gg.get("/rest/features")
    for key, flag in FEATURES.items():
        assert features[key] is flags[flag], key
    assert features["event_use_json"] is False, "events are MessagePack"
    assert "allow_broadcast" not in features, "the broadcast alarm line went with v1.8.0"


# -- release check -----------------------------------------------------------------------------------------


def test_latest_release_is_checked(dev_gg):
    status = dev_gg.system_status()
    r = github.release(dev_gg)
    assert r["success"] is True
    assert r["tag_name"] == r["version"], "the tag without its leading v"
    assert r["current_version"] == status["firmware_version"]
    assert r["build_target"] == status["build_target"]
    assert r["update_available"] is (_version_tuple(r["version"]) > _version_tuple(r["current_version"]))
    asset = "Genius-Gateway_%s_%s.bin" % (status["build_target"], r["version"].replace(".", "-"))
    assert r["download_url"].endswith("/v" + r["version"] + "/" + asset)


def test_release_check_that_fails_says_why(dev_gg):
    """GitHub not reachable and GitHub's limit of requests used up are told apart; a limit names the time it
    ends. Which of them the bench meets is not in the hands of the test, so it takes the answer as it comes -
    a check that succeeds carries no error at all."""
    r = dev_gg.get("/rest/github-release", timeout=30)
    if r["success"]:
        assert "error" not in r and "error_code" not in r and "retry_at" not in r
        return
    assert r["error_code"] in ("unreachable", "rate_limited", "refused", "bad_answer")
    assert r["error"], "a sentence for the user"
    if r["error_code"] == "rate_limited":
        assert "limit" in r["error"]
        assert 0 < r["retry_at"] - time.time() < 3700, "GitHub's limit ends within the hour"
    else:
        assert "retry_at" not in r
    if r["error_code"] == "unreachable":
        assert "cannot reach GitHub" in r["error"]


def test_all_releases_carry_only_firmware_files(dev_gg):
    r = github.release(dev_gg, all_releases=True)
    assert r["build_target"] == dev_gg.system_status()["build_target"]
    releases = r["releases"]
    assert releases, "at least one release with firmware"
    for release in releases:
        assert re.match(r"^v?\d+\.\d+\.\d+$", release["tag_name"]) and release["assets"], "tags up to 1.0.1 have no v"
        assert all(a["name"].endswith(".bin") and a["browser_download_url"].startswith("https://")
                   for a in release["assets"])
    latest = "v" + github.release(dev_gg)["version"]
    assert any(rel["tag_name"] == latest and any(r["build_target"] in a["name"] for a in rel["assets"])
               for rel in releases), "the latest release has a file for this board"


def test_all_releases_name_their_breaking_changes(dev_gg):
    """What the release notes mark as a breaking change (an alert of the kind CAUTION) comes with the list,
    one text per change, without the quote marks. v1.4.0 named two, v1.5.0 none - release notes that are
    published stay as they are, so these two can be relied on."""
    releases = {rel["tag_name"]: rel for rel in github.release(dev_gg, all_releases=True)["releases"]}
    assert all(isinstance(rel["breaking"], list) and all(isinstance(text, str) and text for text in rel["breaking"])
               for rel in releases.values()), "a list of texts for every release"
    assert releases["v1.5.0"]["breaking"] == []
    first, second = releases["v1.4.0"]["breaking"]
    assert first.startswith("**The build target has changed from `seeed-xiao-esp32s3` to `gg-v1_0`.**")
    assert "\n- **Original Genius Gateway hardware**" in first and "- **Fully custom hardware**" in first, \
        "the list of the block, line by line"
    assert second.startswith("With this build, the frontend needs to be manually reloaded")
    assert not any(line.startswith(">") or "[!CAUTION]" in line for text in (first, second) for line in text.split("\n"))
    assert "Export your smoke detectors" not in first + second, "the WARNING block before them is none"


# -- WiFi --------------------------------------------------------------------------------------------------


def test_wifi_status_describes_the_connection(dev_gg):
    w = dev_gg.get("/rest/wifiStatus")
    assert w["hostname"] and " " not in w["hostname"], "the host name - without a need to read the WiFi settings"
    assert w["status"] == 3, "connected"
    assert w["mac_address"].replace(":", "").lower() == dev_gg.mac_id
    assert w["local_ip"] == urlparse(dev_gg.base).hostname
    assert w["rssi"] < 0 and 1 <= w["channel"] <= 14 and w["ssid"]


def test_wifi_scan_finds_the_own_network(dev_gg):
    """Scans only; the settings are never read (they hold the password)."""
    assert dev_gg.request("GET", "/rest/scanNetworks").status_code == 202
    end = time.time() + 30
    while True:
        r = dev_gg.request("GET", "/rest/listNetworks")
        if r.status_code == 200 or time.time() > end:
            break
        time.sleep(2)
    assert r.status_code == 200
    networks = r.json()["networks"]
    assert networks and all("ssid" in n and n["rssi"] < 0 for n in networks)
    assert dev_gg.get("/rest/wifiStatus")["ssid"] in [n["ssid"] for n in networks]


# -- time --------------------------------------------------------------------------------------------------


def _parse(t):
    return datetime.datetime.fromisoformat(t.replace("Z", "+00:00")[:19])


def test_time_is_synchronized(dev_gg):
    s = dev_gg.get("/rest/ntpStatus")
    assert s["status"] == 1, "synchronized"
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    assert abs((_parse(s["utc_time"]) - now).total_seconds()) < 120


def test_time_zone_change_moves_the_local_time(dev_gg):
    found = dev_gg.get("/rest/ntpSettings")
    try:
        dev_gg.post("/rest/ntpSettings", dict(found, tz_label="Asia/Kolkata", tz_format="IST-5:30"))
        time.sleep(2)
        s = dev_gg.get("/rest/ntpStatus")
        offset = (_parse(s["local_time"]) - _parse(s["utc_time"])).total_seconds()
        assert abs(offset - 5.5 * 3600) < 60, "local time follows the time zone (UTC+5:30)"
    finally:
        dev_gg.post("/rest/ntpSettings", found)
    assert dev_gg.get("/rest/ntpSettings") == found


# -- migrations --------------------------------------------------------------------------------------------


def test_migrations_are_listed_and_retry_answers(dev_gg):
    listed = dev_gg.get("/rest/migrations")["migrations"]
    assert listed, "at least the device file migration"
    r = dev_gg.post("/rest/migrations/retry")
    assert r["success"] is True
    assert dev_gg.get("/rest/migrations")["migrations"] == listed


# -- radio -------------------------------------------------------------------------------------------------


def test_radio_is_up_and_configured(dev_gg):
    assert dev_gg.get("/rest/cc1101/status") == {"state": "ok", "mode": "rx", "configured": True, "offRemaining": 0}
    assert dev_gg.get("/rest/cc1101/state")["state_success"] is True


def test_radio_status_event_goes_to_the_new_subscriber_only(dev_gg):
    """The current state for a client that subscribes, as the REST snapshot has it - not again for the
    clients that are subscribed already."""
    snapshot = dev_gg.get("/rest/cc1101/status")
    with EventStream(dev_gg, "cc1101_status") as first:
        event = first.wait("cc1101_status", timeout=5)
        assert event is not None and event.data == snapshot
        t = time.time()
        with EventStream(dev_gg, "cc1101_status") as second:
            assert second.wait("cc1101_status", timeout=5) is not None
            time.sleep(2)
        assert first.since(t, "cc1101_status") == [], "the first subscriber got the new one's event too"


def test_radio_pins_are_valid(dev_gg):
    pins = dev_gg.get("/rest/cc1101-pins")
    valid = {g["num"] for g in dev_gg.get("/rest/cc1101/valid-pins")["gpios"] if not g["reserved"]}
    assert pins["configured"] is True
    used = {k: pins[k] for k in ("csn", "miso", "mosi", "sck", "gdo0")}
    assert set(used.values()) <= valid and len(set(used.values())) == 5, "valid, distinct GPIOs"
    profile = dev_gg.get("/rest/cc1101/pin-profile")
    assert profile["label"]
    assert any(p["pins"] == dict(used, spi_host=pins["spi_host"]) for p in profile["presets"]), \
        "the pins of a preset of this board"


def test_wiring_test_of_the_own_pins_finds_the_chip_and_the_radio_runs_again(dev_gg):
    pins = dev_gg.get("/rest/cc1101-pins")
    wiring = {k: pins[k] for k in ("csn", "miso", "mosi", "sck", "gdo0", "spi_host")}
    r = dev_gg.post("/rest/cc1101/probe", wiring, timeout=30)
    assert (r["success"], r["spi_ok"], r["chip_detected"], r["gdo0_ok"]) == (True, True, True, True)
    assert (r["partnum"], r["version"]) == (0, 20)
    end = time.time() + 15
    while dev_gg.get("/rest/cc1101/status") != {"state": "ok", "mode": "rx", "configured": True, "offRemaining": 0} and time.time() < end:
        time.sleep(1)
    assert dev_gg.get("/rest/cc1101/status") == {"state": "ok", "mode": "rx", "configured": True, "offRemaining": 0}, "set up again"
    assert dev_gg.get("/rest/cc1101-pins") == pins, "nothing stored"


def test_wiring_test_of_an_invalid_pin_set_is_refused(dev_gg):
    pins = dev_gg.get("/rest/cc1101-pins")
    twice = {k: pins[k] for k in ("csn", "miso", "mosi", "sck", "gdo0", "spi_host")}
    twice["mosi"] = twice["miso"]
    assert dev_gg.request("POST", "/rest/cc1101/probe", json=twice, timeout=30).status_code == 400
    assert dev_gg.get("/rest/cc1101/status")["state"] == "ok"


# -- app version -------------------------------------------------------------------------------------------


def test_app_version_is_sent_to_a_new_subscriber(dev_gg):
    with EventStream(dev_gg, "app_version") as stream:
        event = stream.wait("app_version", timeout=5)
    assert event is not None
    assert event.data["version"].startswith(dev_gg.system_status()["firmware_version"] + "-")
