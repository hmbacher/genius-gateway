"""REST client for a Genius Gateway."""
import time
import weakref

import requests

DEVICES = "/rest/gateway-devices"
LINES = "/rest/alarm-lines"

_sessions = weakref.WeakSet()


def forget_connections(base_url):
    """Close the connections every session of the run keeps open to this gateway; their next request opens
    a new one. Call it after the gateway was away - a restart, or its WiFi started anew. It has forgotten
    its connections then and no client was told: a request on a kept connection is answered with a reset.
    The session that waited for the gateway has found that out already; one that is used again only later -
    the guest's, the one without a login - would find it out in a test that has nothing to do with it."""
    for gateway in list(_sessions):
        if gateway.base == base_url.rstrip("/"):
            gateway.session.close()


class Gateway:
    """A signed-in REST session. `get`, `post` and `put` return JSON and raise on an error status;
    `request` returns the response as it is, for tests that expect a refusal."""

    def __init__(self, base_url, username=None, password=None, timeout=10):
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self.username = username
        self._password = password
        self.session = requests.Session()
        _sessions.add(self)
        if username is not None:
            self.sign_in()

    def sign_in(self):
        self.session = requests.Session()
        r = self.session.post(self.base + "/rest/signIn", json={"username": self.username, "password": self._password},
                              timeout=self.timeout)
        r.raise_for_status()
        self.session.headers["Authorization"] = "Bearer " + r.json()["access_token"]

    @property
    def ws_base(self):
        return self.base.replace("https://", "wss://").replace("http://", "ws://")

    def request(self, method, path, **kw):
        kw.setdefault("timeout", self.timeout)
        return self.session.request(method, self.base + path, **kw)

    def get(self, path, **kw):
        r = self.request("GET", path, **kw)
        r.raise_for_status()
        return r.json()

    def post(self, path, body=None, **kw):
        r = self.request("POST", path, json=body, **kw)
        r.raise_for_status()
        return r.json() if r.content else None

    def put(self, path, body=None, **kw):
        r = self.request("PUT", path, json=body, **kw)
        r.raise_for_status()
        return r.json() if r.content else None

    def anonymous(self):
        """The same gateway without a login."""
        return Gateway(self.base, timeout=self.timeout)

    # -- identity and state -------------------------------------------------------------------

    def mac(self):
        """MAC address of the WiFi station, as the gateway reports it."""
        return self.get("/rest/wifiStatus").get("mac_address", "")

    def system_status(self):
        return self.get("/rest/systemStatus")

    def wait_until_answering(self, timeout=600):
        """Wait until the gateway answers and accepts the login again. Returns the seconds waited."""
        started = time.time()
        while True:
            try:
                self.sign_in()
                self.system_status()
                forget_connections(self.base)
                return time.time() - started
            except (requests.RequestException, KeyError, ValueError):
                if time.time() - started >= timeout:
                    raise
            time.sleep(5)

    def wait_settled(self, min_uptime=90):
        """After a restart the gateway republishes everything to the broker for a while, which slows down
        whatever else it publishes. Wait until it has been up for `min_uptime` seconds."""
        uptime = self.system_status()["uptime"]
        if uptime < min_uptime:
            time.sleep(min_uptime - uptime)

    def restart(self, timeout=120):
        """Restart the gateway and wait until it answers again. Returns the seconds it took."""
        started = time.time()
        self.request("POST", "/rest/restart")
        return self.wait_for_restart(started, timeout)

    def wait_for_restart(self, since, timeout=120):
        """Wait until the gateway answers again after a restart that was asked for at `since` - it may still
        answer for some seconds before it goes down. Returns the seconds since `since`."""
        time.sleep(2)
        while time.time() - since < timeout:
            try:
                self.sign_in()
                if self.system_status()["uptime"] < time.time() - since + 5:
                    return time.time() - since
            except (requests.RequestException, KeyError, ValueError):
                pass
            time.sleep(2)
        raise TimeoutError("The gateway did not come back within %d s after the restart" % timeout)

    # -- smoke detectors and alarm lines ------------------------------------------------------

    def devices(self):
        return self.get(DEVICES)["devices"]

    def device(self, device_id):
        return next((d for d in self.devices() if d["id"] == device_id), None)

    def put_device(self, device):
        """Add or change one smoke detector."""
        return self.put(DEVICES + "/device", device, timeout=20)

    def delete_device(self, device_id):
        return self.post(DEVICES + "/device/delete", {"id": device_id}, timeout=20)

    def lines(self):
        return self.get(LINES)["lines"]

    def set_lines(self, lines):
        return self.post(LINES, {"lines": lines}, timeout=20)
