"""Keeping the device under test as the run found it: a backup on disk, a comparison, a restore.

A gateway on a bench still hears real smoke detectors: last-seen times, signal strengths and event logs
change during a run without any test touching them. "As found" therefore means the identity of the
smoke detectors and alarm lines and the settings a test may change - and no setting that holds a secret.

The backup holds the complete smoke detector and alarm line lists as the REST API delivers them. It is
written to a file before the first test, so that a run that breaks off can still be undone by hand.
"""
import json
import os
import time

from . import testdata

SETTINGS = ("/rest/gateway-settings", "/rest/wslogger", "/rest/alarm-publishing", "/rest/haSettings",
            "/rest/packet-visualizer", "/rest/report-settings")


def gateway_configuration(gg):
    devices = sorted(_identity(d) for d in gg.devices())
    # the lines of the gateway: what it only hears around it comes and goes with the radio (a firmware
    # without adoption has no such lines - every line of it is one of the gateway)
    lines = sorted([line["id"], line.get("name"), line.get("acquisition")] for line in gg.lines()
                   if line.get("registered", True))
    return {"devices": devices, "lines": lines, "settings": {path: gg.get(path) for path in SETTINGS}}


def _identity(device):
    return [device["id"], device.get("location"), (device.get("smokeDetector") or {}).get("sn"),
            (device.get("radioModule") or {}).get("sn")]


def differences(before, after):
    """Human-readable list of what differs between two snapshots; empty if nothing does."""
    found = []
    for part in ("devices", "lines"):
        gone = [row for row in before[part] if row not in after[part]]
        new = [row for row in after[part] if row not in before[part]]
        if gone:
            found.append("%s missing or changed: %s" % (part, gone))
        if new:
            found.append("%s new or changed: %s" % (part, new))
    for path, value in before["settings"].items():
        now = after["settings"].get(path)
        if now != value:
            keys = sorted(k for k in set(value) | set(now or {}) if value.get(k) != (now or {}).get(k))
            found.append("%s differs in: %s" % (path, ", ".join(keys)))
    return found


# -- backup and restore -------------------------------------------------------------------------------


def backup(gg, directory, name):
    """Write the smoke detectors, alarm lines and settings of the gateway to a file. Returns (data, path)."""
    data = {"taken": time.strftime("%Y-%m-%dT%H:%M:%S"), "devices": gg.devices(), "lines": gg.lines(),
            "settings": {path: gg.get(path) for path in SETTINGS}}
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "%s-%s.json" % (name, time.strftime("%Y%m%d-%H%M%S")))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return data, path


def restore(gg, data):
    """Put back what the backup holds and the gateway lacks: smoke detectors that are missing or lost their
    identity, alarm lines that are missing, settings that differ. Made-up test data is not restored, and
    nothing the gateway has beyond the backup is removed. Returns a list of what was done."""
    done = []

    now = {d["id"]: d for d in gg.devices()}
    for device in data["devices"]:
        if testdata.is_made_up(device):
            continue
        if device["id"] not in now or _identity(now[device["id"]]) != _identity(device):
            gg.put_device(device)
            done.append("smoke detector %d put back" % device["id"])
            time.sleep(0.5)

    # A line that was only heard is not put back: the gateway lists it again when it hears it. A registered
    # one comes back listed - only its adoption makes it a line of the gateway again.
    lines = gg.lines()
    missing = [line for line in data["lines"]
               if not testdata.is_test_line(line["id"]) and line.get("registered", True)
               and line["id"] not in {x["id"] for x in lines}]
    if missing:
        gg.set_lines(lines + missing)
        done.extend("alarm line %d put back - it has to be adopted again" % line["id"] for line in missing)

    for path, value in data["settings"].items():
        if gg.get(path) != value:
            gg.post(path, value)
            done.append("settings %s put back" % path)
    return done
