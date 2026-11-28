"""Removing what tests added: made-up smoke detectors, the made-up alarm line, Home Assistant areas."""
import time

from . import testdata


def remove_test_data(dev_gg, ha, locations=()):
    """Delete every made-up smoke detector and made-up alarm line from Dev-GG, and Home Assistant
    areas that did not exist before the run and carry one of `locations`."""
    removed = False
    for device in dev_gg.devices():
        if testdata.is_test_device(device["id"]):
            dev_gg.delete_device(device["id"])
            removed = True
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
