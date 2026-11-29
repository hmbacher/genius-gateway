"""Home Assistant access: states over REST, the registries over the WebSocket API."""
import json
import time

import requests
import websocket


class HomeAssistant:
    def __init__(self, base_url, token):
        self.base = base_url.rstrip("/")
        self._token = token
        self.session = requests.Session()
        self.session.headers["Authorization"] = "Bearer " + token

    # -- REST ---------------------------------------------------------------------------------

    def state(self, entity_id):
        """The state object of an entity, None if Home Assistant has none."""
        r = self.session.get(self.base + "/api/states/" + entity_id, timeout=15)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    def call_service(self, domain, service, entity_id):
        """Run a service on one entity, e.g. call_service("switch", "turn_on", "switch.x")."""
        r = self.session.post(self.base + "/api/services/%s/%s" % (domain, service), json={"entity_id": entity_id},
                              timeout=15)
        r.raise_for_status()

    def wait_state(self, entity_id, value, timeout=60):
        """Wait until the entity has the state `value`. Returns the last state seen."""
        end = time.time() + timeout
        seen = None
        while True:
            obj = self.state(entity_id)
            seen = obj["state"] if obj else None
            if seen == value or time.time() >= end:
                return seen
            time.sleep(1)

    # -- WebSocket API ------------------------------------------------------------------------

    def call(self, **message):
        """One command of the WebSocket API, e.g. call(type="config/entity_registry/list")."""
        ws = websocket.create_connection(self.base.replace("http", "ws", 1) + "/api/websocket", timeout=20)
        try:
            ws.recv()
            ws.send(json.dumps({"type": "auth", "access_token": self._token}))
            ws.recv()
            ws.send(json.dumps(dict(message, id=1)))
            while True:
                reply = json.loads(ws.recv())
                if reply.get("id") == 1:
                    if not reply.get("success", True):
                        raise RuntimeError("Home Assistant refused %s: %s" % (message.get("type"), reply.get("error")))
                    return reply.get("result")
        finally:
            ws.close()

    def entities(self):
        return self.call(type="config/entity_registry/list")

    def devices(self):
        return self.call(type="config/device_registry/list")

    def areas(self):
        return self.call(type="config/area_registry/list")

    def areas_by_id(self):
        return {a["area_id"]: a["name"] for a in self.areas()}

    def entity_by_unique_id(self, unique_id):
        return next((e for e in self.entities() if e.get("unique_id") == unique_id), None)

    def delete_area(self, area_id):
        self.call(type="config/area_registry/delete", area_id=area_id)

    # -- what the gateways put into Home Assistant --------------------------------------------

    def genius_inventory(self):
        """Everything in Home Assistant that comes from a Genius Gateway, plus all areas:
        entities by unique_id, devices by identifier, areas by id."""
        entities = {e["unique_id"]: e["entity_id"] for e in self.entities()
                    if e.get("platform") == "mqtt" and str(e.get("unique_id", "")).startswith("genius-")}
        devices = {}
        for d in self.devices():
            for domain, ident in (tuple(i) for i in d.get("identifiers", []) if len(i) == 2):
                if domain == "mqtt" and str(ident).startswith("genius-"):
                    devices[ident] = d.get("name_by_user") or d.get("name")
        areas = {a["area_id"]: a["name"] for a in self.areas()}
        return {"entities": entities, "devices": devices, "areas": areas}
