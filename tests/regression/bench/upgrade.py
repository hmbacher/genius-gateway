"""An upgrade from an old release to the firmware under test, on the device under test.

The device is saved completely, runs the old release on a file system that only knows how to reach WiFi
and the broker, gets made-up smoke detectors over the old release's REST API - so the old release writes
its own configuration files - and is then upgraded by an OTA upload, as a user would do it. Everything
the device publishes during that time goes below gg-test/ instead of homeassistant/: Home Assistant never
sees the device under test as an old release. At the end the saved flash is written back.
"""
import hashlib
import json
import os
import time

import requests

from .env import normalize_mac
from .flash import FileSystemImage, filesystem_partition, parse_partition_table, PARTITION_TABLE_OFFSET, \
    PARTITION_TABLE_SIZE
from .testdata import TEST_LINE

DISCOVERY_PREFIX = "gg-test/upgrade/"
RELEASES = "https://github.com/hmbacher/genius-gateway/releases/download"

# What the old release needs to get online. Everything else it creates itself, in its own format.
KEEP_FILES = ("/.fs_initialized", "/config/wifiSettings.json", "/config/mqttSettings.json",
              "/config/securitySettings.json", "/config/apSettings.json", "/config/ntpSettings.json",
              "/config/cc1101-pins.json", "/config/alarm-publishing.json")

# Made-up installation, in the format of the releases up to v1.5.0: alarms as a list of the smoke detector,
# faults as fields of the readout.
OLD_DEVICES = [
    {"id": 900201, "location": "Upgrade Read Out", "isAlarming": False, "registration": 3,
     "readoutTime": "2026-05-04T10:00:00.000Z", "readoutProtocolVersion": 2,
     "alarms": [{"startTime": "2026-03-01T08:00:00.000Z", "endTime": "2026-03-01T08:02:30.000Z", "endingReason": 0},
                {"startTime": "2026-04-11T19:30:00.000Z", "endTime": "2026-04-11T19:31:00.000Z", "endingReason": 1}],
     "smokeDetector": {"model": 3, "sn": 80900201, "productionDate": "2022-01-15T00:00:00.000Z",
                       "lastSelftest": "2026-04-01T06:00:00.000Z", "deinstallationCount": 2, "alarmCountTotal": 5,
                       "alarmCountLast3Months": 2, "hoursInStorageMode": 7, "warrantyFlags": 0,
                       "batteryLowFault": True, "deviceFault": False, "driftState": 1, "dirtForecastNegative": False},
     "radioModule": {"model": 4, "sn": 70900201, "lineId": TEST_LINE, "lineCharacter": "A", "lineNumber": 0,
                     "radioStateMask": 0, "radioSwitchMask": 0, "radioInterference": 5.0, "radioNetworkFault": False}},
    {"id": 900202, "location": "Upgrade Manual", "isAlarming": False, "registration": 2, "alarms": [],
     "smokeDetector": {"model": 3, "sn": 80900202, "productionDate": "2023-06-01T00:00:00.000Z"},
     "radioModule": {"model": 0, "sn": 0}},
    {"id": 900203, "location": "Upgrade Old Module", "isAlarming": False, "registration": 3,
     "readoutTime": "2026-05-04T11:00:00.000Z", "readoutProtocolVersion": 2, "alarms": [],
     "smokeDetector": {"model": 3, "sn": 80900203, "productionDate": "2021-03-10T00:00:00.000Z",
                       "lastSelftest": "2026-04-01T06:00:00.000Z", "deinstallationCount": 0, "alarmCountTotal": 0,
                       "alarmCountLast3Months": 0, "hoursInStorageMode": 0, "warrantyFlags": 0,
                       "batteryLowFault": False, "deviceFault": False, "driftState": 0, "dirtForecastNegative": False},
     "radioModule": {"model": 2, "sn": 70900203, "lineId": TEST_LINE, "lineCharacter": "B", "lineNumber": 2,
                     "lineManual": True}},
]
OLD_LINES = [{"id": TEST_LINE, "name": "Upgrade line", "created": "2026-01-01T00:00:00Z", "acquisition": 2}]
OLD_GATEWAY_SETTINGS = {"alert_on_unknown_detectors": False, "add_alarm_line_from_commissioning_packet": True,
                        "add_alarm_line_from_alarm_packet": False, "add_alarm_line_from_line_test_packet": True}


def release_binary(version, target, directory):
    """Path of the firmware file of a release: taken from `directory` if it is there - checked against the
    .md5 next to it - else downloaded from the GitHub release and checked against the MD5 published with it.
    A release that is no longer on GitHub (v1.6.0) has to be put into `directory` by hand."""
    name = "Genius-Gateway_%s_%s.bin" % (target, version.replace(".", "-"))
    path = os.path.join(directory, name)
    if os.path.isfile(path):
        md5_path = path[:-4] + ".md5"
        if os.path.isfile(md5_path):
            with open(path, "rb") as f, open(md5_path, encoding="utf-8") as m:
                if hashlib.md5(f.read()).hexdigest() != m.read().strip().lower():
                    raise RuntimeError("%s does not match the MD5 next to it" % path)
        return path
    os.makedirs(directory, exist_ok=True)
    binary = requests.get("%s/v%s/%s" % (RELEASES, version, name), timeout=120)
    if binary.status_code == 404:
        raise FileNotFoundError("v%s is not on GitHub (any more): put %s and its .md5 into %s"
                                % (version, name, directory))
    binary.raise_for_status()
    md5 = requests.get("%s/v%s/%s" % (RELEASES, version, name[:-4] + ".md5"), timeout=60)
    md5.raise_for_status()
    if hashlib.md5(binary.content).hexdigest() != md5.text.strip().lower():
        raise RuntimeError("%s: the download does not match the MD5 published with the release" % name)
    with open(path, "wb") as f:
        f.write(binary.content)
    with open(path[:-4] + ".md5", "w", encoding="utf-8") as f:
        f.write(md5.text.strip())
    return path


def version_tuple(version):
    return tuple(int(part) for part in version.split("."))


def minimal_filesystem(image, device_name):
    """A file system for the old release, made from the image of the device: only what it needs to get
    online, and Home Assistant discovery switched on below the test prefix."""
    fs = FileSystemImage(image)
    for path in sorted(fs.files()):
        if path not in KEEP_FILES:
            fs.delete(path)
    fs.write("/config/haSettings.json", json.dumps({
        "enabled": True, "discovery_prefix": DISCOVERY_PREFIX, "device_name": device_name,
        "manufacturer": "Genius Gateway Project", "model": "Genius Gateway"}).encode())
    return fs.data()


class UpgradeRun:
    """One upgrade of the device under test. Call run(); restore() puts the device back in any case."""

    def __init__(self, gateway, broker, serial, expected_mac, work_dir):
        self.gg, self.broker, self.serial = gateway, broker, serial
        self.mac = normalize_mac(expected_mac)
        self.work_dir = work_dir
        self.backup_path = None
        self.log = []
        # results
        self.old_version = self.new_version = None
        self.old_state = self.new_state = None
        self.old_retained = self.new_retained = None
        self.traffic = []
        self.status = []  # what the status topic of the gateway said after the upload: [{"t", "payload"}]
        self.gateway_log = None  # file with the log of the upgraded gateway: the serial log pauses meanwhile

    def _note(self, text):
        self.log.append("%s %s" % (time.strftime("%H:%M:%S"), text))

    # -- flash ----------------------------------------------------------------------------------

    def save_device(self):
        """Read the complete flash into a file. Refuses if the chip on the serial port is not the device
        under test."""
        on_port = self.serial.mac()
        if on_port != self.mac:
            raise RuntimeError("The chip on %s has MAC %s, the device under test is %s - nothing was written."
                               % (self.serial.port, on_port, self.mac))
        os.makedirs(self.work_dir, exist_ok=True)
        path = os.path.join(self.work_dir, "dev-gg-%s-flash-%s.bin" % (self.mac, time.strftime("%Y%m%d-%H%M%S")))
        self.serial.read(0, self.serial.flash_size(), path)
        with open(path, "rb") as f:
            self.flash = f.read()
        self.partitions = parse_partition_table(
            self.flash[PARTITION_TABLE_OFFSET:PARTITION_TABLE_OFFSET + PARTITION_TABLE_SIZE])
        fs = filesystem_partition(self.partitions)
        FileSystemImage(self.flash[fs.offset:fs.offset + fs.size]).files()  # the backup must be readable
        self.backup_path = path
        self._note("flash saved to %s" % path)
        # every backup is the size of the flash: keep this one and the two before it
        older = sorted(f for f in os.listdir(self.work_dir)
                       if f.startswith("dev-gg-%s-flash-" % self.mac) and f.endswith(".bin"))[:-3]
        for name in older:
            os.remove(os.path.join(self.work_dir, name))

    def restore(self):
        """Write the saved flash back and wait for the device. Does nothing if nothing was saved."""
        if not self.backup_path:
            return
        self.serial.write(0, self.backup_path)
        self._note("flash written back")
        self.wait_for_firmware(None)
        left = self.broker.retained("gg-test/#", 4)
        if left:
            self.broker.plant({topic: "" for topic in left})

    def install_old_release(self, binary):
        fs = filesystem_partition(self.partitions)
        app0 = next(p for p in self.partitions if p.name == "app0")
        otadata = next(p for p in self.partitions if p.name == "otadata")
        if os.path.getsize(binary) > app0.size:
            raise RuntimeError("%s does not fit the app partition" % os.path.basename(binary))
        device_name = "Genius Gateway (%s)" % self.mac
        fs_path = os.path.join(self.work_dir, "upgrade-minimal-fs.bin")
        with open(fs_path, "wb") as f:
            f.write(minimal_filesystem(self.flash[fs.offset:fs.offset + fs.size], device_name))
        blank = os.path.join(self.work_dir, "upgrade-blank-otadata.bin")
        with open(blank, "wb") as f:
            f.write(b"\xff" * otadata.size)  # no OTA slot selected: the device starts app0
        # What a newer firmware noted outside the file system must not be there either: a gateway that never
        # ran the firmware under test has no note that its alarm lines were taken over as registered (v1.8.0)
        nvs = next(p for p in self.partitions if p.name == "nvs")
        blank_nvs = os.path.join(self.work_dir, "upgrade-blank-nvs.bin")
        with open(blank_nvs, "wb") as f:
            f.write(b"\xff" * nvs.size)
        self.serial.write(fs.offset, fs_path, after="no-reset")
        self.serial.write(otadata.offset, blank, after="no-reset")
        self.serial.write(nvs.offset, blank_nvs, after="no-reset")
        self.serial.write(app0.offset, binary)
        self._note("old release, a minimal file system and an empty NVS written")

    # -- the device over the network -------------------------------------------------------------

    def wait_for_firmware(self, version, timeout=180):
        """Wait until the device answers (with this firmware version, if given). Returns the version."""
        end = time.time() + timeout
        seen = None
        while time.time() < end:
            try:
                self.gg.sign_in()
                seen = self.gg.system_status()["firmware_version"]
                if version is None or seen == version:
                    return seen
            except (requests.RequestException, KeyError, ValueError):
                pass
            time.sleep(2)
        raise TimeoutError("The device did not come up with firmware %s (last seen: %s)" % (version, seen))

    def wait_for_broker(self, timeout=90):
        end = time.time() + timeout
        while time.time() < end:
            if self.gg.get("/rest/mqttStatus").get("connected"):
                return
            time.sleep(2)
        raise TimeoutError("The device did not connect to the broker")

    def state(self):
        return {"devices": self.gg.get("/rest/gateway-devices"), "lines": self.gg.get("/rest/alarm-lines"),
                "gateway-settings": self.gg.get("/rest/gateway-settings"), "haSettings": self.gg.get("/rest/haSettings"),
                "alarm-publishing": self.gg.get("/rest/alarm-publishing"),
                "system": self.gg.system_status()}

    def seed_old_installation(self):
        """Made-up smoke detectors, an alarm line and settings, written by the old release itself."""
        for device in OLD_DEVICES:
            self.gg.put("/rest/gateway-devices/device", device, timeout=20)
            time.sleep(1)
        self.gg.post("/rest/alarm-lines", {"lines": OLD_LINES}, timeout=20)
        self.gg.post("/rest/gateway-settings", OLD_GATEWAY_SETTINGS, timeout=20)
        time.sleep(4)

    def upload(self, binary):
        """OTA upload as the web interface does it: the MD5 file first if there is one, then the firmware."""
        md5 = binary[:-4] + ".md5"
        for path in ([md5] if os.path.isfile(md5) else []) + [binary]:
            with open(path, "rb") as f:
                r = self.gg.request("POST", "/rest/uploadFirmware", files={"file": (os.path.basename(path), f)},
                                    timeout=300)
            r.raise_for_status()

    # -- the whole run ---------------------------------------------------------------------------

    def run(self, old_version, old_binary, new_version, new_binary):
        self.old_version, self.new_version = old_version, new_version
        self.save_device()
        self.install_old_release(old_binary)
        self.wait_for_firmware(old_version)
        self.wait_for_broker()
        self.seed_old_installation()
        self.old_state = self.state()
        time.sleep(6)
        self.old_retained = self.broker.retained("gg-test/#", 4)
        self._note("%s runs, %d retained topics" % (old_version, len(self.old_retained)))

        status_topic = "genius-gateway/%s/status" % self.mac
        with self.broker.watch("gg-test/#", status_topic) as watch:
            time.sleep(3)
            started = time.time()
            self.upload(new_binary)
            uploaded = time.time()
            self.wait_for_firmware(new_version)
            self.wait_for_broker()
            # the first connect: old topics are cleared, the gateway's entities switched, everything published
            time.sleep(10)
            watch.quiet("gg-test/", idle=8, timeout=120, since=uploaded)
            self.traffic = [{"t": round(m.time - started, 3), "topic": m.topic, "payload": m.payload}
                            for m in watch.since(started) if not m.retained and m.topic != status_topic]
            self.status = [{"t": round(m.time - started, 3), "payload": m.payload}
                           for m in watch.since(uploaded) if not m.retained and m.topic == status_topic]
        self.new_state = self.state()
        self.new_state["migrations"] = self.gg.get("/rest/migrations")
        self.new_retained = self.broker.retained("gg-test/#", 4)
        self._note("%s runs after the upload, %d messages recorded" % (new_version, len(self.traffic)))
        self.save_gateway_log()
        return self

    def save_gateway_log(self):
        """Keep what the upgraded gateway logged since its start: esptool has the serial port during the
        upgrade, so the serial log of the run says nothing about it."""
        try:
            lines, after = [], 0
            for _ in range(200):
                answer = self.gg.get("/rest/log", params={"after": after})
                lines += answer["lines"]
                after = answer["next"]
                if not answer["more"]:
                    break
            path = os.path.join(self.work_dir, "..", "upgrade-from-%s-%s-gateway-log.jsonl"
                                % (self.old_version, time.strftime("%Y%m%d-%H%M%S")))
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps({"system": self.new_state["system"], "status": self.status}) + "\n")
                for line in lines:
                    f.write(json.dumps(line) + "\n")
            self.gateway_log = os.path.abspath(path)
        except Exception as error:  # evidence only: a run is not lost over it
            self._note("log of the upgraded gateway not saved: %s" % error)
