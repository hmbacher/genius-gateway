"""Mount events of old FM Pro modules (family 0x33, type 0x04): the detector taken off its base, put back.

A made-up smoke detector with an old FM Pro on the made-up line, and a made-up module that is not registered.
A mount event is an entry of the detector's activity log - one per event, however many copies arrive - and
leaves the status flags alone: the Dismounted status comes from status changes only. The tests build on
each other, with one restart.
"""
import time

import pytest

from bench import simulator as sim
from bench import testdata
from bench.events import EventStream
from conftest import device_events, status_of, wait_for

PRO = 900245                         # made-up detector with an old FM Pro
RM_UNKNOWN = sim.module_of(900246)   # not registered
MOUNT, STATUS_PACKET = 6, 2          # activity log entry types (src/GeniusDeviceStatus.h)


@pytest.fixture(scope="module")
def pro(made_up):
    made_up(testdata.detector(PRO, "Regression Mount Pro", radio_model=testdata.RM_FM_PRO))
    time.sleep(3)


def mount_entries(dev_gg):
    return [e for e in device_events(dev_gg, PRO) if e["type"] == MOUNT]


def wait_for_entries(dev_gg, count, timeout=15):
    """The mount event entries once there are `count` of them - or what there is after `timeout`."""
    wait_for(lambda: len(mount_entries(dev_gg)) >= count, timeout=timeout)
    return mount_entries(dev_gg)


# -- logged once per event ----------------------------------------------------------------------------------


def test_taken_off_its_base_is_logged(dev_gg, simulator, pro):
    simulator.send(sim.mount_event(PRO, sim.MOUNT_DISMOUNTED), "Mount event: taken off (made-up 70900245)")
    entries = wait_for_entries(dev_gg, 1)
    assert len(entries) == 1, "one entry for all copies"
    entry = entries[-1]
    assert entry["mount"] == sim.MOUNT_DISMOUNTED
    assert entry.get("time"), "logged with its time"
    assert "set" not in entry and "cleared" not in entry
    assert not status_of(dev_gg, PRO), "no status flag"


def test_the_same_event_again_soon_is_a_copy(dev_gg, simulator, pro):
    """A frame of the same event within 30 s - here with another sequence number, so the gateway does not
    drop it as a repetition of the last frame - is a copy of it."""
    simulator.send(sim.mount_event(PRO, sim.MOUNT_DISMOUNTED), "Mount event: taken off again (made-up)", settle=4)
    assert len(mount_entries(dev_gg)) == 1


def test_put_back_is_logged(dev_gg, simulator, pro):
    simulator.send(sim.mount_event(PRO, sim.MOUNT_MOUNTED), "Mount event: put back (made-up 70900245)")
    entries = wait_for_entries(dev_gg, 2)
    assert len(entries) == 2
    assert entries[-1]["mount"] == sim.MOUNT_MOUNTED
    assert not status_of(dev_gg, PRO), "putting it back sets no status either"


def test_taken_off_again_right_away_is_new(dev_gg, simulator, pro):
    """Only the newest mount event counts: after "put back", "taken off" is a new event at once."""
    simulator.send(sim.mount_event(PRO, sim.MOUNT_DISMOUNTED), "Mount event: taken off once more (made-up)")
    entries = wait_for_entries(dev_gg, 3)
    assert len(entries) == 3 and entries[-1]["mount"] == sim.MOUNT_DISMOUNTED


def test_web_clients_are_told(dev_gg, simulator, pro):
    """The log changed: the device list is reloaded by the web interface on device-status."""
    with EventStream(dev_gg, "device-status") as stream:
        time.sleep(1)
        t = time.time()
        simulator.send(sim.mount_event(PRO, sim.MOUNT_MOUNTED), "Mount event: put back again (made-up)")
        event = stream.wait("device-status", lambda d: True, since=t, timeout=20)
    assert event is not None, "device-status after the mount event"
    assert wait_for_entries(dev_gg, 4)[-1]["mount"] == sim.MOUNT_MOUNTED


def test_removed_is_logged(dev_gg, simulator, pro):
    simulator.send(sim.mount_event(PRO, sim.MOUNT_REMOVED), "Mount event: removed (made-up 70900245)")
    entries = wait_for_entries(dev_gg, 5)
    assert len(entries) == 5 and entries[-1]["mount"] == sim.MOUNT_REMOVED


def test_an_unknown_event_value_is_left_aside(dev_gg, simulator, pro):
    count = len(device_events(dev_gg, PRO))
    simulator.send(sim.mount_event(PRO, 0x03), "Mount event with an unknown value (made-up)", settle=4)
    assert len(device_events(dev_gg, PRO)) == count


def test_a_module_that_is_not_registered(dev_gg, simulator, pro):
    devices = len(dev_gg.devices())
    frame = sim.mount_event(PRO, sim.MOUNT_DISMOUNTED)
    frame = frame[:9] + RM_UNKNOWN.to_bytes(4, "big") + frame[13:14] + RM_UNKNOWN.to_bytes(4, "big") + frame[18:]
    simulator.send(frame, "Mount event of an unregistered made-up module", settle=4)
    assert len(dev_gg.devices()) == devices, "no device is added"


# -- the status flag stays what status changes say -----------------------------------------------------------


def test_put_back_does_not_end_the_dismounted_status(dev_gg, simulator, pro):
    simulator.send(sim.status_change(PRO, set_mask=sim.DISMOUNTED), "Status change: dismounted (made-up)")
    assert wait_for(lambda: (status_of(dev_gg, PRO).get(sim.DISMOUNTED) or {}).get("active") is True)
    count = len(mount_entries(dev_gg))
    simulator.send(sim.mount_event(PRO, sim.MOUNT_MOUNTED), "Mount event: put back, flag set (made-up)")
    assert wait_for_entries(dev_gg, count + 1)[-1]["mount"] == sim.MOUNT_MOUNTED
    time.sleep(2)
    state = status_of(dev_gg, PRO)[sim.DISMOUNTED]
    assert state["active"] is True and state["source"] == STATUS_PACKET, "the flag is left alone"


def test_a_status_change_ends_it(dev_gg, simulator, pro):
    simulator.send(sim.status_change(PRO, cleared_mask=sim.DISMOUNTED), "Status change: mounted (made-up)")
    assert wait_for(lambda: (status_of(dev_gg, PRO).get(sim.DISMOUNTED) or {}).get("active") is False)


# -- restart ------------------------------------------------------------------------------------------------


def test_the_log_survives_a_restart(dev_gg, pro):
    time.sleep(6)  # the writer task saves at the latest 5 s after a change
    before = device_events(dev_gg, PRO)
    assert len([e for e in before if e["type"] == MOUNT]) >= 6
    dev_gg.restart()
    time.sleep(20)
    assert device_events(dev_gg, PRO) == before
