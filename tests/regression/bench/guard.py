"""Safety rules of the test bench, enforced in code.

The suite changes settings, adds and deletes smoke detectors and - in the radio tests - transmits.
It must never do any of that to a gateway that is in productive use:

* The device under test (Dev-GG) is named in the bench file. Before the first test the suite reads
  the MAC address of the gateway behind that URL and stops if it is the productive gateway (Prod-GG),
  or if it is not the MAC the bench file expects.
* Radio tests reach every gateway in range. They only run while Prod-GG is proven not to listen: its
  status topic on the broker says `offline`, or - if the bench file names Prod-GG's address and an
  administrator - the suite has switched its radio off (POST /rest/cc1101/radio) and it still is.
  That request, the radio status and the MAC address are all the suite ever asks of Prod-GG.
"""
import time

from .env import normalize_mac

RADIO, RADIO_STATUS = "/rest/cc1101/radio", "/rest/cc1101/status"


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


class ProdRadio:
    """The radio of Prod-GG, switched off for the radio tests instead of unplugging the gateway.

    `connect()` returns a client signed in to Prod-GG as administrator (bench.gateway.Gateway). Prod-GG
    switches its radio on again by itself when the time is up - a run that dies does not leave it deaf.
    """
    OFF_SECONDS = 3600   # asked for at a time
    RENEW_BELOW = 900    # asked for again when less than this is left

    def __init__(self, connect, prod_mac):
        self._connect, self._mac = connect, normalize_mac(prod_mac)
        self.gateway = None
        self.switched_off = False   # by this run
        self.found_off = False      # it was off already: then it is not switched on at the end

    def switch_off(self):
        """(allowed, reason)"""
        try:
            gateway = self._connect()
            mac = normalize_mac(gateway.mac())
        except Exception as e:  # noqa: BLE001 - the reason must not carry the address or the login
            return False, "Prod-GG is online and could not be reached to switch its radio off (%s)" % type(e).__name__
        if mac != self._mac:
            return False, "the gateway behind PROD_GG_URL is not Prod-GG (MAC %s) - nothing was switched" % mac
        try:
            found = gateway.request("GET", RADIO_STATUS)
            answer = gateway.request("POST", RADIO, json={"on": False, "seconds": self.OFF_SECONDS})
        except Exception as e:  # noqa: BLE001
            return False, "Prod-GG is online and did not answer the request to switch its radio off (%s)" \
                % type(e).__name__
        if answer.status_code == 404:
            return False, "Prod-GG is online and its firmware cannot switch the radio off - switch the gateway off"
        if answer.status_code != 200:
            try:
                why = answer.json().get("reason", "")
            except ValueError:
                why = ""
            return False, "Prod-GG is online and refused to switch its radio off (HTTP %d %s)" \
                % (answer.status_code, why)
        if answer.json().get("mode") != "off":
            return False, "Prod-GG is online and its radio did not go off"
        self.gateway = gateway
        self.found_off = found.status_code == 200 and found.json().get("mode") == "off"
        self.switched_off = True
        return True, "Prod-GG is online, its radio is switched off for the radio tests"

    def still_off(self):
        """(ok, reason), asked before every radio test. Asks for more time when it runs low."""
        if not self.switched_off:
            return True, ""
        try:
            status = self.gateway.get(RADIO_STATUS)
            if status.get("mode") != "off":
                return False, "the radio of Prod-GG is on again (switched on by hand, or Prod-GG restarted)"
            if status.get("offRemaining", 0) < self.RENEW_BELOW:
                self.gateway.post(RADIO, {"on": False, "seconds": self.OFF_SECONDS})
        except Exception as e:  # noqa: BLE001
            return False, "Prod-GG did not answer - its radio may be on again (%s)" % type(e).__name__
        return True, ""

    def switch_on(self, attempts=3):
        """After the last radio test. Returns None, or what went wrong."""
        if not self.switched_off or self.found_off:
            return None
        problem = None
        for _ in range(attempts):
            try:
                if self.gateway.post(RADIO, {"on": True}).get("mode") != "off":
                    self.switched_off = False
                    return None
                problem = "it still reports off"
            except Exception as e:  # noqa: BLE001
                problem = type(e).__name__
            time.sleep(2)
        return "the radio of Prod-GG could not be switched on again (%s) - it comes back by itself within " \
               "%d minutes, or switch it on in its web interface" % (problem, self.OFF_SECONDS // 60)


def radio_tests_allowed(broker, prod_mac, prod_radio=None):
    """(allowed, reason). Radio tests need a Prod-GG that does not listen: off, proven by its status topic,
    or - with `prod_radio` - its radio switched off by this run."""
    if not prod_mac:
        return False, "PROD_GG_MAC is not set in the bench file"
    status = broker.gateway_status(normalize_mac(prod_mac))
    if status == "offline":
        return True, "Prod-GG is offline"
    if status is None:
        return False, "Prod-GG has no status topic on the broker - cannot prove that it is off"
    if prod_radio is None:
        return False, "Prod-GG is %s - switch it off before radio tests, or name it in the bench file " \
                      "(PROD_GG_URL, PROD_GG_USER, PROD_GG_PASSWORD) to have its radio switched off" % status
    return prod_radio.switch_off()
