"""Adoption of made-up alarm lines.

An alarm line only becomes a registered one of the gateway by adoption: after `POST /rest/alarm-lines/adopt`
the gateway waits for the start of a line test or network test that one of the smoke detectors of the line
sends. Here the simulator sends that start as a made-up radio module - the way a test gets a registered line.
Whoever calls this needs the fixture `simulator`: it is radio, Prod-GG does not listen meanwhile.
"""
import time

from . import simulator as sim
from . import testdata

ADOPT = "/rest/alarm-lines/adopt"
CANCEL = ADOPT + "/cancel"
STARTER = 900299  # the made-up radio module the tests of the adoptions are started at
STOP_AFTER_S = 4  # the gateway ends the test that long after its start was heard


def state(gateway):
    return gateway.get(ADOPT)


def wait_idle(gateway, timeout=40):
    """Wait until no adoption waits and the gateway has ended the test of the last one."""
    end = time.time() + timeout
    while state(gateway)["active"]:
        if time.time() >= end:
            raise TimeoutError("the adoption on the gateway did not end within %d s" % timeout)
        time.sleep(0.5)


def line_of(gateway, line_id):
    return next((line for line in gateway.lines() if line["id"] == line_id), None)


def prove(simulator, line_id, starter=STARTER, code=0x03, mode=sim.LINE_TEST_START):
    """Send the start of a test of the made-up line, as a smoke detector of the line does."""
    assert testdata.is_test_line(line_id), "only made-up alarm lines are tested"
    return simulator.send(sim.line_test(starter, line_id, mode, code=code), "Test start (adoption of a made-up line)",
                          settle=1)


def adopt(gateway, simulator, line_id, starter=STARTER, code=0x03, mode=sim.LINE_TEST_START, wait_end=True):
    """Adopt the made-up alarm line the gateway lists. Returns the line as the gateway has it afterwards."""
    assert testdata.is_test_line(line_id), "only made-up alarm lines are adopted"
    wait_idle(gateway)
    started = gateway.post(ADOPT, {"lineId": line_id})
    assert started["state"] == "waiting" and started["lineId"] == line_id, started
    prove(simulator, line_id, starter, code, mode)
    end = time.time() + 20
    while not (line_of(gateway, line_id) or {}).get("registered"):
        if time.time() >= end:
            gateway.request("POST", CANCEL)
            raise TimeoutError("the gateway did not adopt the made-up line %d" % line_id)
        time.sleep(0.4)
    if wait_end:
        wait_idle(gateway)
    return line_of(gateway, line_id)


def register(gateway, simulator, lines, **kw):
    """Store the alarm lines and adopt every made-up one that is not registered - the lines a test needs as
    lines of the gateway. A line whose smoke detectors do not tell its line setting takes it from the packet
    that proves the adoption; the line setting the caller asked for is stored again afterwards.
    Returns the list of the gateway."""
    gateway.set_lines(lines)
    adopted = False
    for line in gateway.lines():
        if testdata.is_test_line(line["id"]) and not line.get("registered"):
            adopt(gateway, simulator, line["id"], **kw)
            adopted = True
    if adopted:
        wanted = {line["id"]: (line.get("lineCodeSource", 0), line.get("lineCode")) for line in lines}
        found = gateway.lines()
        if any(line["id"] in wanted and (line.get("lineCodeSource", 0), line.get("lineCode")) != wanted[line["id"]]
               for line in found):
            gateway.set_lines([_with_setting(line, wanted.get(line["id"])) for line in found])
    return gateway.lines()


def _with_setting(line, setting):
    if setting is None:
        return line
    source, code = setting
    line = {k: v for k, v in line.items() if k != "lineCode"}
    line["lineCodeSource"] = source
    if code is not None:
        line["lineCode"] = code
    return line
