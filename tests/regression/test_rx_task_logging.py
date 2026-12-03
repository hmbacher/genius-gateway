"""The task that receives the radio packets must not print - no hardware needed.

One log line of 200 characters takes 17 ms on the serial port; the copies of a frame follow each other
10 ms apart, so the two copies after every line were lost (measured on 2026-11-30). Whatever that task
executes logs with DEFER_LOGx (src/DeferredLog.h), which only queues the line.

The functions below are the ones the reception task runs for a packet, and the ones the handling task
right below it runs for every new packet (receiving and handling are two tasks since the release after
v1.6.2 - a line printed while a packet is handled no longer costs copies, but it still delays the packets
that wait behind it). A function that is called from there and is missing here is not checked: add it when
one of the two tasks gets a new call.
"""
import os
import re

import pytest

from bench.env import REPO_ROOT

RX_TASK_FUNCTIONS = {
    "src/GeniusGateway.cpp": [
        "GeniusGateway::_rx_packets", "GeniusGateway::_handlePacket", "GeniusGateway::_handleStatusChange",
        "GeniusGateway::_addAlarmLineFromPacket",
        "GeniusGateway::_recordProbeResponse", "GeniusGateway::_requestAlarmStateEmit",
        "GeniusGateway::_requestDeviceStatusEmit", "GeniusGateway::_requestHaPublishOfAdded",
    ],
    "src/GeniusDevicesService.cpp": [
        "GeniusDevicesService::moduleHeard", "GeniusDevicesService::learnAlarmLine", "GeniusDevicesService::setAlarm",
        "GeniusDevicesService::resetAlarm", "GeniusDevicesService::applyStatusChange",
        "GeniusDevicesService::applyModuleMissing", "GeniusDevicesService::applyModulePresent",
        "GeniusDevicesService::applyMountEvent",
        "GeniusDevicesService::AddGeniusDevice", "GeniusDevicesService::isSmokeDetectorKnown",
        "GeniusDevicesService::mqttPublishDeviceState", "GeniusDevicesService::_publishSmokeDetectorAttributes",
        "GeniusDevicesService::_updateAlarmingState", "GeniusDevicesService::_updateStatusSummary",
        "GeniusDevicesService::_syncRuntimeTable",
    ],
    "src/AlarmLinesService.cpp": [
        "AlarmLinesService::learnLineCode", "AlarmLinesService::addAlarmLineFromPacket", "AlarmLinesService::addAlarmLine",
    ],
    "src/AlarmBlocker.cpp": ["AlarmBlocker::blockAlarm", "AlarmBlocker::alarmEnded"],
    "src/WSLogger.cpp": ["WSLogger::logPacket"],
    "src/cc1101.c": ["cc1101_receive_data", "cc1101_read_rx_fifo", "cc1101_read_rx_bytes", "cc1101_read_front_packet",
                     "cc1101_recover_rx_fifo", "cc1101_restart_receiver", "cc1101_flush_rx_fifo", "cc1101_set_rx_state"],
}
# Output at a level that is compiled in (CORE_DEBUG_LEVEL=3: info and above), or straight to the port
PRINTS = re.compile(r"\b(ESP_LOG[IWE]|log_[iwe]|ESP_EARLY_LOG[IWE])\s*\(|\bSerial\.print|\bprintf\s*\(")
CASES = [(path, name) for path, names in RX_TASK_FUNCTIONS.items() for name in names]


def bodies(source, name):
    """The bodies of every definition of `name` in `source` (overloads included), with their first line."""
    found = []
    # a definition starts in the first column (a call inside another function is indented)
    for match in re.finditer(r"^[A-Za-z_][^\n;#]*\b" + re.escape(name) + r"\s*\([^;{]*\)\s*(?:const\s*)?\{", source,
                             re.M):
        depth, at = 0, match.end() - 1
        while True:
            if source[at] == "{":
                depth += 1
            elif source[at] == "}":
                depth -= 1
                if depth == 0:
                    break
            at += 1
        found.append((source.count("\n", 0, match.start()) + 1, source[match.start():at + 1]))
    return found


@pytest.mark.parametrize("path, name", CASES, ids=[name.split("::")[-1] for _, name in CASES])
def test_function_of_the_reception_task_does_not_print(path, name):
    source = open(os.path.join(REPO_ROOT, path), encoding="utf-8").read()
    found = bodies(source, name)
    assert found, "%s is not defined in %s any more - correct the list of this test" % (name, path)
    printing = []
    for first_line, body in found:
        for offset, line in enumerate(body.split("\n")):
            code = line.split("//")[0]
            if PRINTS.search(code):
                printing.append("%s:%d  %s" % (path, first_line + offset, line.strip()[:100]))
    assert printing == [], "log output in the packet reception task (use DEFER_LOGx):\n" + "\n".join(printing)


def test_the_test_finds_a_log_line():
    """The check itself: a body with a log line is reported, one with DEFER_LOGx and a comment is not."""
    source = 'void A::f(int x)\n{\n    ESP_LOGI(TAG, "x");\n}\nvoid A::g()\n{\n    DEFER_LOGI(TAG, "x"); // not ESP_LOGI(\n}\n'
    assert PRINTS.search(bodies(source, "A::f")[0][1])
    assert not any(PRINTS.search(line.split("//")[0]) for line in bodies(source, "A::g")[0][1].split("\n"))
