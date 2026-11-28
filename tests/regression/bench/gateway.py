"""REST client for a Genius Gateway."""
import requests


class Gateway:
    """A signed-in REST session. `get` returns JSON and raises on an error status;
    `request` returns the response as it is, for tests that expect a refusal."""

    def __init__(self, base_url, username=None, password=None, timeout=10):
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.username = username
        if username is not None:
            r = self.session.post(self.base + "/rest/signIn", json={"username": username, "password": password},
                                  timeout=timeout)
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

    # -- identity -----------------------------------------------------------------------------

    def mac(self):
        """MAC address of the WiFi station, as the gateway reports it."""
        return self.get("/rest/wifiStatus").get("mac_address", "")

    def system_status(self):
        return self.get("/rest/systemStatus")

    def anonymous(self):
        """The same gateway without a login."""
        return Gateway(self.base, timeout=self.timeout)
