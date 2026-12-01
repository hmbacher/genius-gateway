"""The counters of the reception (GET /rest/cc1101/statistics) follow what comes over the radio: every copy
of a frame is a packet, all but the first are repetitions, and none is left unhandled."""
from bench import simulator as sim
from bench import testdata
from conftest import wait_for

STATISTICS = "/rest/cc1101/statistics"
LINE = testdata.TEST_LINE + 6
DEVICE = 900268
COPIES = 50


def test_copies_of_a_frame_are_counted(dev_gg, simulator):
    before = dev_gg.get(STATISTICS)
    # a detector the gateway does not know: the frame is received and handled, and changes nothing
    simulator.send(sim.status_change(DEVICE, set_mask=sim.BATTERY_LOW, line=LINE), "Statistics: copies",
                   repeat=COPIES, settle=2)

    def counted():
        now = dev_gg.get(STATISTICS)
        return now if now["packets"] - before["packets"] >= COPIES else None

    after = wait_for(counted, timeout=10) or dev_gg.get(STATISTICS)
    got = {name: after[name] - before[name] for name in before if name != "uptime"}
    # other transmitters on the band may add packets, never take any away
    assert got["packets"] >= COPIES, got
    assert got["repetitions"] >= COPIES - 1, got
    assert got["repetitions"] < got["packets"], "the first copy is no repetition: %s" % got
    assert got["notHandled"] == 0, got
    assert got["notLogged"] == 0, got
