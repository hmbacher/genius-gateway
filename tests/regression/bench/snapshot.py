"""What "left as found" means: the configuration of the device under test, without what changes by itself.

A gateway on a bench still hears real smoke detectors: last-seen times, signal strengths and event logs
change during a run without any test touching them. The snapshot therefore keeps the identity of the
smoke detectors and alarm lines and the settings a test may change - and no setting that holds a secret.
"""

SETTINGS = ("/rest/gateway-settings", "/rest/wslogger", "/rest/alarm-publishing", "/rest/haSettings",
            "/rest/packet-visualizer", "/rest/report-settings")


def gateway_configuration(gg):
    devices = sorted([d["id"], d.get("location"), (d.get("smokeDetector") or {}).get("sn"),
                      (d.get("radioModule") or {}).get("sn")] for d in gg.devices())
    lines = sorted([line["id"], line.get("name"), line.get("acquisition")] for line in gg.lines())
    return {"devices": devices, "lines": lines, "settings": {path: gg.get(path) for path in SETTINGS}}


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
