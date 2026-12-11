"""The task that receives the radio packets must not print - no hardware needed.

One log line of 200 characters takes 17 ms on the serial port; the copies of a frame follow each other
10 ms apart, so the two copies after every line were lost (measured on 2026-11-30). Since the log goes
through a buffer in RAM (lib/framework/LogBuffer.h, after v1.7.0) a log macro no longer prints: ESP_LOGx and
log_x format the line and store it, and a task of the lowest priority carries it to the serial port. What
still prints is everything that goes around the log: Serial.print, printf, and the early and ROM variants.

Checked here: the build sends the log through the buffer, the buffer is installed before anything else runs,
and the functions below print nothing directly. They are the ones the reception task runs for a packet, and
the ones the handling task right below it runs for every new packet (receiving and handling are two tasks
since v1.7.0). A function that is called from there and is missing here is not checked: add it when one of
the two tasks gets a new call.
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
# Output that does not go through the log buffer
PRINTS = re.compile(r"\b(ESP_EARLY_LOG[EWIDV]|ESP_DRAM_LOG[EWIDV]|isr_log_[ewidv]|log_printf|ets_printf|esp_rom_printf)\s*\("
                    r"|\bSerial\d?\.(print|write)|(?<![\w.])printf\s*\(|\bputs\s*\(")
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
    assert printing == [], "output past the log buffer in the packet reception task (use ESP_LOGx):\n" + "\n".join(printing)


def test_the_test_finds_a_print():
    """The check itself: a body that prints is reported, one with a log macro and a comment is not."""
    source = ('void A::f(int x)\n{\n    Serial.printf("x");\n}\nvoid A::g()\n{\n    ESP_LOGI(TAG, "x"); // not printf(\n}\n'
              'void A::h()\n{\n    ESP_EARLY_LOGW(TAG, "x");\n}\nvoid A::i()\n{\n    snprintf(b, 4, "x");\n}\n')
    assert PRINTS.search(bodies(source, "A::f")[0][1])
    assert PRINTS.search(bodies(source, "A::h")[0][1])
    for quiet in ("A::g", "A::i"):
        assert not any(PRINTS.search(line.split("//")[0]) for line in bodies(source, quiet)[0][1].split("\n"))


def test_the_build_sends_the_log_through_the_buffer():
    """Without USE_ESP_IDF_LOG the log macros of the Arduino core print straight to the serial port."""
    ini = open(os.path.join(REPO_ROOT, "platformio.ini"), encoding="utf-8").read()
    flags = [line.split(";")[0].strip() for line in ini.splitlines()]
    assert "-D USE_ESP_IDF_LOG" in flags
    assert "-D CORE_DEBUG_LEVEL=5" in flags, "every level is compiled in - the level is a setting of the device"
    # ... and a build with other flags does not get through: it would look the same and log past the buffer
    buffer = open(os.path.join(REPO_ROOT, "lib", "framework", "LogBuffer.cpp"), encoding="utf-8").read()
    assert re.search(r"#if !defined\(USE_ESP_IDF_LOG\)\s*\n#error", buffer)
    assert re.search(r"#if !defined\(CORE_DEBUG_LEVEL\) \|\| CORE_DEBUG_LEVEL != 5\s*\n#error", buffer)


def test_the_libraries_log_up_to_debug():
    """Their verbose lines are the steps of loops that run all the time (175 lines a second on an idle
    gateway): they pushed everything else out of the log and made the syslog output feed itself."""
    ini = open(os.path.join(REPO_ROOT, "platformio.ini"), encoding="utf-8").read()
    options = [line.split(";")[0].strip() for line in ini.splitlines()]
    assert "CONFIG_LOG_MAXIMUM_LEVEL_DEBUG=y" in options
    assert "CONFIG_LOG_MAXIMUM_LEVEL_VERBOSE=y" not in options


def test_the_buffer_is_installed_before_anything_else_runs():
    main = open(os.path.join(REPO_ROOT, "src", "main.cpp"), encoding="utf-8").read()
    _, setup = bodies(main, "setup")[0]
    statements = [line.strip() for line in setup.split("\n")[2:] if line.strip() and not line.strip().startswith("//")]
    assert statements[0] == "LogBuffer::begin();", "the first statement of setup() is %s" % statements[0]


def test_the_chip_report_of_the_core_is_left_out():
    """With debug lines compiled in the Arduino core prints a report around setup(), straight to the
    USB port, where it waits for a reader: three minutes until the start went on with none."""
    source = open(os.path.join(REPO_ROOT, "lib", "framework", "LogBuffer.cpp"), encoding="utf-8").read()
    for name in ("printBeforeSetupInfo", "printAfterSetupInfo"):
        found = bodies(source, name)
        assert len(found) == 1, "%s of the core is not replaced" % name
        assert found[0][1].split("{", 1)[1].strip("{} \t\r\n") == "", "%s does something" % name


def test_storing_a_line_prints_nothing():
    """The output function of the log runs in the task that logs - the reception task among them."""
    source = open(os.path.join(REPO_ROOT, "lib", "framework", "LogBuffer.cpp"), encoding="utf-8").read()
    printing = [line.strip() for line in source.split("\n") if PRINTS.search(line.split("//")[0])]
    assert printing == []
    assert "esp_log_set_vprintf(hook)" in source
