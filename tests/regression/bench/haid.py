"""The ids smoke detectors and alarm lines have towards Home Assistant.

Node of the discovery topics, device identifier and start of the unique ids of the entities. From v1.8.0 on
they end with the gateway that announces them (genius-<id>-<mac>, genius-alarmline-<id>-<mac>): the same
detector on two gateways is two devices in Home Assistant. Up to v1.7.0 they were genius-<id> and
genius-alarmline-<id>. The topics of the states carry the id of v1.7.0 in both cases - they are below the
gateway (homeassistant/genius-gateway-<mac>/genius-<id>/...).
"""

GATEWAY = None  # MAC of Dev-GG; its fixture sets it


def _mac(mac):
    mac = mac or GATEWAY
    assert mac, "the MAC of Dev-GG is not known yet - the dev_gg fixture sets it"
    return mac


def detector(device_id, mac=None):
    """Id of a smoke detector as the gateway with this MAC announces it (Dev-GG if none is given)."""
    return "genius-%d-%s" % (device_id, _mac(mac))


def line(line_id, mac=None):
    """Id of an alarm line as the gateway with this MAC announces it (Dev-GG if none is given)."""
    return "genius-alarmline-%d-%s" % (line_id, _mac(mac))


def old_detector(device_id):
    """Id of a smoke detector up to v1.7.0, and the name of its state topics in every version."""
    return "genius-%d" % device_id


def old_line(line_id):
    """Id of an alarm line up to v1.7.0, and the name of its state topics in every version."""
    return "genius-alarmline-%d" % line_id
