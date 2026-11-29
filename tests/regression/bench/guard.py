"""Safety rules of the test bench, enforced in code.

The suite changes settings, adds and deletes smoke detectors and - in the radio tests - transmits.
It must never do any of that to a gateway that is in productive use:

* The device under test (Dev-GG) is named in the bench file. Before the first test the suite reads
  the MAC address of the gateway behind that URL and stops if it is the productive gateway (Prod-GG),
  or if it is not the MAC the bench file expects.
* Radio tests reach every gateway in range. They only run while Prod-GG is proven to be off: its
  status topic on the broker must say `offline`.
"""
from .env import normalize_mac


class BenchError(Exception):
    """The bench is not in a state the suite may run in."""


def check_device_under_test(reported_mac, expected_dev_mac, prod_mac):
    """Raise unless the gateway that answered is the one the suite may change."""
    mac = normalize_mac(reported_mac)
    if not mac:
        raise BenchError("The gateway did not report a MAC address - refusing to run against an unknown device.")
    if prod_mac and mac == normalize_mac(prod_mac):
        raise BenchError("The configured gateway is Prod-GG (%s). The suite never runs against it." % mac)
    if not expected_dev_mac:
        raise BenchError("DEV_GG_MAC is not set in the bench file - the suite only runs against a named device.")
    if mac != normalize_mac(expected_dev_mac):
        raise BenchError("The gateway behind DEV_GG_URL has MAC %s, the bench file expects %s."
                         % (mac, normalize_mac(expected_dev_mac)))
    return mac


def radio_tests_allowed(broker, prod_mac):
    """(allowed, reason). Radio tests need Prod-GG off, proven by its status topic."""
    if not prod_mac:
        return False, "PROD_GG_MAC is not set in the bench file"
    status = broker.gateway_status(normalize_mac(prod_mac))
    if status == "offline":
        return True, "Prod-GG is offline"
    if status is None:
        return False, "Prod-GG has no status topic on the broker - cannot prove that it is off"
    return False, "Prod-GG is %s - switch it off before radio tests" % status
