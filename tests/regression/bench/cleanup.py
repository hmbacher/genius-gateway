"""Removing what tests added: made-up smoke detectors and alarm lines, the Home Assistant areas their locations
created, and retained broker topics the gateway left of them."""
import json
import re
import time

from . import testdata

_DEVICE = re.compile(r"/genius-(\d+)/")
_LINE = re.compile(r"/genius-alarmline-(\d+)/")


def remove_test_data(dev_gg, ha, locations=(), pause=0.5):
    """Delete every made-up smoke detector and made-up alarm line from Dev-GG, one after the other, and Home
    Assistant areas that did not exist before the run and carry one of `locations`."""
    removed = False
    for device in dev_gg.devices():
        if testdata.is_test_device(device["id"]):
            dev_gg.delete_device(device["id"])
            removed = True
            time.sleep(pause)
    lines = dev_gg.lines()
    if any(testdata.is_test_line(line["id"]) for line in lines):
        dev_gg.set_lines([line for line in lines if not testdata.is_test_line(line["id"])])
        removed = True
    if ha is not None and locations:
        if removed:
            time.sleep(5)  # Home Assistant drops the devices first; an area with devices is not "left behind" yet
        for area_id, name in ha.areas_by_id().items():
            if area_id not in ha.found["areas"] and name in locations:
                ha.delete_area(area_id)


def is_made_up(topic):
    device = _DEVICE.search(topic)
    if device and testdata.is_test_device(int(device.group(1))):
        return True
    line = _LINE.search(topic)
    return bool(line and testdata.is_test_line(int(line.group(1))))


def leftovers_of_made_up_devices(retained, dev_mac):
    """Retained topics the device under test published for made-up smoke detectors and alarm lines that it no
    longer has: state topics below its own tree, and discovery configs that point into it. Topics of other
    gateways are never included."""
    tree = "genius-gateway-%s/" % dev_mac
    found = []
    for topic, payload in retained.items():
        if not is_made_up(topic):
            continue
        if topic.endswith("/config"):
            try:
                belongs = tree in str(json.loads(payload).get("~", ""))
            except ValueError:
                belongs = False
        else:
            belongs = ("/" + tree) in topic
        if belongs:
            found.append(topic)
    return sorted(found)
