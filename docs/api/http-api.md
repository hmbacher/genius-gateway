# HTTP API Documentation

## Introduction

### Common Response Codes

- **200 OK** - Request successful
- **400 Bad Request** - Invalid JSON or missing required fields
- **401 Unauthorized** - No valid token, or the endpoint needs an administrator and the signed-in user is none. Only `/rest/uploadFirmware` answers a user without admin privileges with **403 Forbidden** instead
- **500 Internal Server Error** - Server-side error

!!! note "Unknown paths"
    A path below `/rest` that the firmware does not know is answered with the web interface (HTTP 200, HTML), not with 404. A client should check the content type (`application/json`) of a response.

### Authorization Levels
- **✅ Public** - No authentication required (public endpoints like `/rest/signIn`)
- **🔒 User** - Requires valid JWT token (most read operations)
- **🛡️ Admin** - Requires valid JWT token with admin privileges (configuration changes, system operations)

### Authentication Header Format

For authenticated endpoints, include JWT token:
```
Authorization: Bearer <token>
```

## Genius Gateway Endpoints

### Overview

| Endpoint | Method | Auth | Description |
|----------|--------|------|-------------|
| `/rest/gateway-devices` | GET | 🔒 | Read the smoke detector devices |
| `/rest/gateway-devices` | POST | 🛡️ | Replace the smoke detector devices |
| `/rest/gateway-devices/device` | PUT | 🛡️ | Add or update one smoke detector |
| `/rest/gateway-devices/device/delete` | POST | 🛡️ | Delete one smoke detector |
| `/rest/gateway-devices/device/reset-status` | POST | 🛡️ | Reset a smoke detector's status flags |
| `/rest/gateway-devices/reorder` | POST | 🛡️ | Change the order of the smoke detectors |
| `/rest/gateway-devices/import/begin` | POST | 🛡️ | Start a chunked device import |
| `/rest/gateway-devices/import/chunk` | POST | 🛡️ | Add devices to the running import |
| `/rest/gateway-devices/import/commit` | POST | 🛡️ | Replace the device list with the imported devices |
| `/rest/gateway-devices/import/abort` | POST | 🛡️ | Discard the running import |
| `/rest/gateway-devices/runtime` | GET | 🔒 | Last seen / signal of supervised radio modules |
| `/rest/gateway-devices/unreadable` | GET | 🛡️ | Smoke detectors whose stored data could not be read |
| `/rest/gateway-devices/unreadable/acknowledge` | POST | 🛡️ | Confirm the loss of those smoke detectors |
| `/rest/alarm-lines` | GET | 🔒 | Read the alarm lines (RF groups) |
| `/rest/alarm-lines` | POST | 🛡️ | Replace the alarm lines |
| `/rest/alarm-lines/do` | POST | 🛡️ | Execute alarm line actions |
| `/rest/alarm-lines/adopt` | GET | 🛡️ | The adoption of an alarm line that is waiting |
| `/rest/alarm-lines/adopt` | POST | 🛡️ | Start the adoption of an alarm line |
| `/rest/alarm-lines/adopt/cancel` | POST | 🛡️ | End the adoption that is waiting |
| `/rest/gateway-settings` | GET, POST | 🛡️ | Configure gateway behavior |
| `/rest/alarm-publishing` | GET | 🔒 | Read the simple alarm publishing settings |
| `/rest/alarm-publishing` | POST | 🛡️ | Configure simple alarm publishing |
| `/rest/report-settings` | GET | 🔒 | Read the header of the PDF report |
| `/rest/report-settings` | POST | 🛡️ | Set the header of the PDF report |
| `/rest/haSettings` | GET, POST | 🛡️ | Configure Home Assistant integration |
| `/rest/end-alarms` | POST | 🛡️ | End all alarms and block the ended ones |
| `/rest/end-alarmblocking` | POST | 🛡️ | End alarm blocking period |
| `/rest/config-check-probe` | POST | 🛡️ | Start a Signal Probe survey |
| `/rest/config-check-probe/stop` | POST | 🛡️ | Finish the running survey now and keep its results |
| `/rest/config-check-probe/cancel` | POST | 🛡️ | Abort the running survey and discard its results |
| `/rest/config-check-probe/discovered` | GET | 🔒 | Unregistered radio modules that answered the last survey |
| `/rest/radio-survey` | GET | 🛡️ | Radio survey: who hears whom, signal of the gateway, map |
| `/rest/radio-survey/discovery` | POST | 🛡️ | Start a discovery: Signal Probe, then line tests |
| `/rest/radio-survey/discovery/lines` | POST | 🛡️ | The alarm lines a discovery tests after its Signal Probe |
| `/rest/radio-survey/discovery/cancel` | POST | 🛡️ | End the discovery now |
| `/rest/radio-survey/discovery/end-test` | POST | 🛡️ | End a line test the discovery could not end |
| `/rest/radio-survey/discovery/dismiss` | POST | 🛡️ | Put the result of the discovery away |
| `/rest/radio-survey/positions` | POST | 🛡️ | Store places on the map and the lock |
| `/rest/radio-survey/clear` | POST | 🛡️ | Forget what the survey holds |
| `/rest/radio-survey/forget` | POST | 🛡️ | Forget one radio module of the survey |
| `/rest/cc1101/state` | GET | 🔒 | Get radio transceiver status |
| `/rest/cc1101/rx` | POST | 🛡️ | Force radio into RX state |
| `/rest/cc1101/status` | GET | 🔒 | Set-up state of the radio |
| `/rest/cc1101/radio` | POST | 🛡️ | Switch the radio off for a limited time, or on again |
| `/rest/cc1101/statistics` | GET | 🛡️ | What the reception counted since the start |
| `/rest/cc1101/probe` | POST | 🛡️ | Test the wiring of a pin set |
| `/rest/cc1101-pins` | GET, POST | 🛡️ | Pin configuration of the radio |
| `/rest/cc1101/pin-profile` | GET | 🔒 | Pin presets of the board |
| `/rest/cc1101/valid-pins` | GET | 🛡️ | GPIOs of the chip for a custom pin set |
| `/rest/wslogger` | GET | 🔒 | Read the WebSocket logger setting |
| `/rest/wslogger` | POST | 🛡️ | Configure WebSocket logger |
| `/rest/wslogger/clients` | GET | 🛡️ | Clients connected to the WebSocket logger |
| `/rest/wslogger/token` | GET | 🛡️ | Read the logger token |
| `/rest/wslogger/token` | POST | 🛡️ | Generate a new logger token |
| `/rest/wslogger/token` | DELETE | 🛡️ | Revoke the logger token |
| `/rest/packet-visualizer` | GET, POST | 🛡️ | Configure packet visualizer |
| `/rest/migrations` | GET | 🔒 | List config migrations with state |
| `/rest/migrations/retry` | POST | 🛡️ | Clear migration failure records |

### Device Management

#### `/rest/gateway-devices`
- **Methods:** GET, POST
- **Auth:** GET 🔒 User, POST 🛡️ Admin
- **Description:** Manage registered smoke detector devices. Every signed-in user can read the list (the Overview page shows it); changing it requires administrator privileges

**GET Response:**
```json
{
  "devices": [
    {
      "id": 1,
      "smokeDetector": {
        "sn": 12345678,
        "productionDate": "2024-01-15T00:00:00Z",
        "model": 0
      },
      "radioModule": {
        "sn": 87654321,
        "productionDate": "2024-01-15T00:00:00Z",
        "model": 0
      },
      "location": "Living Room",
      "isAlarming": false,
      "registration": 1,
      "alarmCount": 1,
      "status": [
        { "flag": 4, "active": true, "since": "2026-11-12T10:55:53Z", "source": 2 },
        { "flag": 2, "active": false, "since": "2026-10-28T09:14:03Z", "source": 1 }
      ],
      "events": [
        { "time": "2025-01-15T10:30:00Z", "type": 5, "end": "2025-01-15T10:35:00Z", "endingReason": 0 },
        { "time": "2026-10-28T09:14:03Z", "type": 1, "set": 0, "cleared": 14 },
        { "time": "2026-11-12T10:55:53Z", "type": 2, "set": 4, "cleared": 0 }
      ]
    }
  ]
}
```

**Device Fields:**

- `id` - Unique device identifier (auto-generated)
- `smokeDetector.sn` - Smoke detector serial number
- `radioModule.sn` - Radio module serial number  
- `location` - Human-readable location string
- `isAlarming` - Current alarm state
- `registration` - How device was added (0=built-in, 1=packet, 2=manual)
- `alarmCount` - Number of alarms of this smoke detector. The alarms themselves are entries of the activity log (`events`), which only keeps the newest ones
- `haEntityIdPrefix` - Read-only, only present once set. Entity-ID prefix the gateway last announced to Home Assistant for this detector (see `rename_entity_ids` in [`/rest/haSettings`](#resthasettings)). A value sent by a client is ignored
- `status` - [Current status](../features/device-management.md#current-status): one entry per status flag whose state is known. A flag without an entry was never reported and is neither OK nor active
    - `flag` - The [status flag](../reverse-engineering/protocol-analysis.md#status-change): `2` device fault, `4` battery low, `8` radio link fault, `16` fault muted on the detector, `32` dismounted; `65536` is set by the gateway itself when another detector reports this detector's radio module as missing
    - `active` - `true` = the fault is present, `false` = reported OK
    - `since` - Since when this state holds (ISO 8601); missing if the gateway's clock was not set at the time
    - `source` - Where the state comes from: `1` acoustic readout, `2` status change received over the air
- `events` - Activity log of the device, oldest first, at most 50 entries (the oldest are dropped). Every entry has a `type` and, unless the gateway's clock was not set, a `time`:
    - `0` device added - `registration`
    - `1` acoustic readout - `set` (flags reported active) and `cleared` (flags reported OK)
    - `2` status change received over the air - `set` and `cleared` hold the flags that changed; a packet that changes nothing is not logged
    - `3` status reset
    - `4` radio link supervision, in three shapes: this detector reports a radio module as missing (`cause` = that module's serial); this detector is reported missing (`set` = 65536, `cause` = the reporting module); or it is no longer reported missing (`cleared` = 65536, `cause` = the module that confirmed it present - missing if its own radio module was heard again)
    - `5` alarm - `time` is the start, `end` the end (missing while it lasts), `endingReason` how it ended (-1=active, 0=detector, 1=manual, 2=cleared on import)
    - `6` mount event, reported by an old FM Pro radio module - `mount`: 0=put back on its base, 1=taken off its base, 2=removed

    An entry can carry `count` (greater than 1) and `last`: the report was made again while its cause lasted and was counted on its entry instead of logged again - `time` is the first report, `last` the latest. Used for a module that stays missing, which is reported up to three times, about five hours apart.

    `status`, `events` and `alarmCount` are owned by the gateway: they are ignored when a device is updated and only taken over for a new device, e.g. from an import file. Files written before v1.6.0 carry an `alarms` list instead (`startTime`, `endTime`, `endingReason`); it is converted into alarm entries, and the status is derived from the last readout.

**POST Request:** Same format as GET response

**POST Response:** 200 OK with updated device list

---

#### `/rest/gateway-devices/device`
- **Method:** PUT
- **Auth:** 🛡️ Admin
- **Description:** Add or update one smoke detector, found by its `id`. An existing device is updated in place; the fields owned by the gateway (see the Device Fields above) keep their value. A new `id` adds the device; `registration` defaults to 2 (manual).
- **Request:** One device object, in the format of an entry of the device list
```json
{
  "id": 1,
  "smokeDetector": { "sn": 12345678, "productionDate": "2024-01-15T00:00:00Z", "model": 0 },
  "radioModule": { "sn": 87654321, "productionDate": "2024-01-15T00:00:00Z", "model": 0 },
  "location": "Living Room"
}
```

**Response:** 200 OK with the stored device (same format as one entry of the device list), 400 if the body is no device object or its `id` is missing or 0, 409 if a new device would exceed the device limit (50 devices, 10 on the build for boards without PSRAM)

---

#### `/rest/gateway-devices/device/delete`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Delete one smoke detector. Its device is also removed from Home Assistant.
- **Request:**
```json
{
  "id": 1
}
```

**Response:** 200 OK with `{"success": true}`, 400 if `id` is missing or 0, 404 if no device has that `id`

If Home Assistant could not be told - the integration is enabled and MQTT is switched on, but the broker is not connected - the answer is `{"success": true, "haInformed": false}`: the detector is deleted, its device stays in Home Assistant until it is removed there. The gateway does not make up for it on the next connect.

---

#### `/rest/gateway-devices/device/reset-status`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Discard the reported faults of a smoke detector: every active status flag becomes unknown again - not OK - until the smoke detector reports a change or an acoustic readout is performed. Flags reported OK are kept. The reset is recorded in the activity log.
- **Request:**
```json
{
  "id": 1
}
```

**Response:** 200 OK with the updated device (same format as one entry of the device list), 404 if no device has that `id`

---

#### `/rest/gateway-devices/reorder`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Put the smoke detectors into a new order. `order` must hold exactly the ids of the current devices, each once.
- **Request:**
```json
{
  "order": [3, 1, 2]
}
```

**Response:** 200 OK with `{"success": true}`, 400 if `order` is missing or is not the current set of ids

---

#### `/rest/gateway-devices/import/begin`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Start a chunked import, which replaces the device list with a list sent in parts, so that a large list does not have to fit into one request. Only one import session runs at a time; a session that gets no request for 60 seconds expires and its devices are discarded.

**Request:** No body

**Response:** 200 OK with the id of the new session, 409 while another session runs
```json
{
  "sessionId": "9f86d081884c7d65"
}
```

---

#### `/rest/gateway-devices/import/chunk`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Add devices to the import session; can be sent as often as needed. Each entry has the format of an entry of the device list; unlike an update, `status`, `events` and `alarmCount` are taken over.
- **Request:**
```json
{
  "sessionId": "9f86d081884c7d65",
  "devices": [
    { "id": 1, "smokeDetector": { "sn": 12345678 }, "radioModule": { "sn": 87654321 }, "location": "Living Room" }
  ]
}
```

**Response:** 200 OK with `{"success": true}`; 400 if `sessionId` or `devices` is missing or an entry has no valid `id` (missing or 0) or an `id` that is in the session already, 409 if the session would exceed the device limit (50 devices, 10 on the build for boards without PSRAM), 410 if the session is unknown or expired. The entries of a rejected chunk that come before the bad entry stay in the session.

---

#### `/rest/gateway-devices/import/commit`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Replace the device list with the devices of the import session and end the session. Devices that are not in the import are deleted, also in Home Assistant.
- **Request:**
```json
{
  "sessionId": "9f86d081884c7d65"
}
```

**Response:** 200 OK with `{"success": true}` as soon as the list is replaced, 410 if the session is unknown or expired. Writing the list to flash and updating Home Assistant follow in the background; their progress is reported with the [`device-import`](websocket-api.md#device-import) WebSocket event.

If the import dropped devices while Home Assistant could not be told (see [`device/delete`](#restgateway-devicesdevicedelete)), the answer is `{"success": true, "haInformed": false}`.

---

#### `/rest/gateway-devices/import/abort`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Discard the import session and the devices sent so far.
- **Request:**
```json
{
  "sessionId": "9f86d081884c7d65"
}
```

**Response:** 200 OK with `{"success": true}`, 410 if the session is unknown

---

#### `/rest/gateway-devices/runtime`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** What the gateway heard of the radio modules with radio link supervision (FM Pro X) since it started. The values are kept in memory only and are not part of the device list; a detector that is not listed has not been heard since the last restart. Changes are announced with the [`device-runtime`](websocket-api.md#device-runtime) WebSocket event

**Response:**
```json
{
  "devices": [
    {
      "id": 1234567890,
      "lastSeen": "2026-11-23T17:14:12.000Z",
      "rssi": -87,
      "rssiTime": "2026-11-23T17:14:12.000Z"
    }
  ]
}
```

- `id` - Device id of the smoke detector
- `lastSeen` - Last packet the detector's radio module originated or transmitted
- `rssi`, `rssiTime` - Signal strength in dBm of the last packet the module transmitted itself, and when. Missing while the module was only heard through another module that forwarded its packet

---

#### `/rest/gateway-devices/unreadable`
- **Method:** GET
- **Auth:** 🛡️ Admin
- **Description:** The gateway stores every smoke detector in a file of its own. A detector whose file could not be read when the gateway started is missing in the device list; it is listed here until the loss is confirmed. The web interface shows these detectors to administrators in a dialog

**Response:**
```json
{
  "devices": [
    {
      "id": 1234567890,
      "label": "Kitchen (smoke detector 12345678)"
    }
  ]
}
```

- `id` - Device id the smoke detector had
- `label` - Location and serial number of the smoke detector, as they were stored last

The list is empty when nothing was lost.

---

#### `/rest/gateway-devices/unreadable/acknowledge`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Confirms the loss: the detectors are no longer reported and what is left of their files is removed

**Response:** 200 OK with `{"success": true}`

---

### Alarm Line Management

#### `/rest/alarm-lines`
- **Methods:** GET, POST
- **Auth:** GET 🔒 User, POST 🛡️ Admin
- **Description:** The alarm lines the gateway knows (RF communication groups): its own - the registered ones - and the ones it only heard. Only a registered line takes [actions](#restalarm-linesdo) and is published to Home Assistant and MQTT; a line becomes one by [adoption](#restalarm-linesadopt)

**GET Response:**
```json
{
  "lines": [
    {
      "id": 123456789,
      "name": "Building A",
      "created": "2025-01-15T10:00:00Z",
      "acquisition": 1,
      "lineCodeSource": 1,
      "lineCode": 3,
      "color": "#257de0",
      "registered": true
    }
  ]
}
```

**Alarm Line Fields:**

- `id` - Unique 32-bit alarm line ID
- `name` - Human-readable alarm line name
- `created` - Creation timestamp
- `acquisition` - How line was discovered (0=built-in, 1=packet, 2=manual, 3=acoustic, 4=signal probe)
- `lineCodeSource` - Where the [line setting](../features/alarm-lines-management.md#line-setting) comes from: 0 = automatic (from the smoke detectors, A.0 when they do not tell it), 1 = set by hand, 2 = taken from a radio packet. Optional in a POST; missing = automatic
- `lineCode` - The line setting as line code, `letter << 4 | number` (A.0 = 0, A.3 = 3, B.2 = 18, H.7 = 119). Only with `lineCodeSource` 1 or 2. Valid: A.0 - G.9, H.0, H.1, H.2, H.4, H.5, H.7; an invalid one makes the line automatic
- `color` - The colour of the line on the [Radio Survey](../features/radio-survey.md) page, as `#rrggbb`. Optional in a POST: a line without one is given the next colour of a table of 16 that no other line has. Any colour is taken; something that is no colour is refused
- `registered` - Read only: `true` for a line of the gateway, `false` for one that is only listed - heard in a radio packet, added by hand or imported. A POST cannot change it: a line the request adds is not registered, a line that is registered stays so as long as it is in the list. Lines the gateway had when it was updated to v1.8.0 were taken over as registered

**POST Request:** Same format as GET response. The list replaces the stored one. Each `id` may appear once, `name` must have 1 to 100 characters and `acquisition` one of the values above; at most 100 lines. Entries with the reserved IDs 0 and 0xFFFFFFFF are left out

**POST Response:** 200 OK with updated alarm line list; 400 if the list fails one of the checks - nothing is changed then. If the request removed lines while Home Assistant could not be told - the integration is enabled and MQTT is switched on, but the broker is not connected - the answer carries `"haInformed": false` next to `lines`: the devices of the removed lines stay in Home Assistant until they are removed there. The field is no part of the list and never appears in a GET

---

#### `/rest/alarm-lines/do`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Execute an alarm line action. The packet is sent for the [line setting](../features/alarm-lines-management.md#line-setting) of the line
- **Request:**
```json
{
  "lineId": 123456789,
  "action": "line-test-start"
}
```

**Actions:**

- `line-test-start`, `line-test-stop` - Start / stop a line test
- `fire-alarm-start`, `fire-alarm-stop` - Start / stop a fire alarm
- `commissioning-start` - Start the radio commissioning of the line

**Responses:** 200 when the transmission started, 404 when the line is not registered, 409 while the [radio is switched off](#restcc1101radio), 500 when the action is unknown, 503 while another action is still being sent

**Response:**
```json
{
  "success": true
}
```

---

#### `/rest/alarm-lines/adopt`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** Adopt an alarm line: make a line the gateway lists a registered one. The gateway waits 5 minutes for the start of a line test or network test that a smoke detector of this line sends - the proof that the detectors of the line are in the hands of whoever asks. A start sent by a gateway is no proof. When it hears the start, the line is registered and the gateway ends the test. One adoption at a time; asked again for the line that is waiting, its 5 minutes start anew

**POST Request:**
```json
{ "lineId": 123456789 }
```

**GET Response / POST Response:**
```json
{
  "success": true,
  "active": true,
  "state": "waiting",
  "lineId": 123456789,
  "secondsLeft": 300
}
```

- `active` - An adoption is waiting or is being finished
- `state` - `waiting` for the test, `ending` (the line is registered, the test is being ended) or `idle`
- `lineId` - The line that is being adopted, 0 when idle
- `secondsLeft` - What is left of the 5 minutes while waiting
- `success` - In the answer to a POST only

**POST Responses:** 200 when the gateway waits; 400 without `lineId`; 404 for a line the gateway does not list; 409 with a `reason` if the line is registered already, another line is being adopted, the radio is not ready or [switched off](#restcc1101radio), or a [discovery](#restradio-surveydiscovery) is running

How it ends is told by the event [`alarm-line-adoption`](websocket-api.md#alarm-line-adoption).

---

#### `/rest/alarm-lines/adopt/cancel`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** End the adoption that is waiting. The line stays as it is. An adoption whose test was heard already is not undone

**Request:** No body

**Response:** 200 OK with `{"success": true}`, also when no adoption waits

---

### Gateway Settings

#### `/rest/gateway-settings`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** Configure gateway behavior and alerts

**GET Response / POST Request:**
```json
{
  "alert_on_unknown_detectors": true
}
```

**Settings:**

- `alert_on_unknown_detectors` - Generate alerts for unregistered devices

A field that is left out of a POST keeps its value (up to v1.6.2 it was set to its default, `true`).

Up to v1.7.0 three more settings - `add_alarm_line_from_commissioning_packet`, `add_alarm_line_from_alarm_packet`, `add_alarm_line_from_line_test_packet` - made an alarm line heard in a packet a line of the gateway. They are gone: every line that is heard is listed, and becomes a line of the gateway by [adoption](#restalarm-linesadopt). A request that still names them is taken; they are ignored.

**POST Response:** 200 OK with updated settings

---

### Simple Alarm Publishing Settings

#### `/rest/alarm-publishing`
- **Methods:** GET, POST
- **Auth:** GET 🔒 User, POST 🛡️ Admin
- **Description:** Configure simple alarm publishing. Every signed-in user can read the settings; changing them requires administrator privileges

**GET Response / POST Request:**
```json
{
  "alarmEnabled": true,
  "alarmTopic": "smarthome/genius-gateway/alarm",
  "faultEnabled": true,
  "faultTopic": "smarthome/genius-gateway/fault",
  "treeEnabled": false,
  "treeBaseTopic": ""
}
```

**Settings:**

- `alarmEnabled` - Enable alarm state publishing to a central MQTT topic
- `alarmTopic` - MQTT topic for global alarm state
- `faultEnabled` - Enable fault publishing (battery low, device faults) to a central MQTT topic
- `faultTopic` - MQTT topic for the [global fault state](mqtt-topics.md#global-fault-state-topic)
- `treeEnabled` - Enable the [MQTT value tree](mqtt-topics.md#mqtt-value-tree)
- `treeBaseTopic` - Root topic of the value tree; empty = `genius-gateway/{mac}`

A POST may carry any subset of these fields; fields that are left out keep their value. A topic must have 1 to 64 characters out of letters, digits, `-`, `_`, `.` and `/`, with no `/` at the start or the end and no empty level (`//`); the wildcards `+` and `#` are not allowed (a broker drops a client that publishes to one). `treeBaseTopic` may also be empty.

**POST Response:** 200 OK with updated settings; 400 if a topic fails the check - nothing is changed then

---

### Report Settings

#### `/rest/report-settings`
- **Methods:** GET, POST
- **Auth:** GET 🔒 User, POST 🛡️ Admin
- **Description:** Header of the PDF report: property and customer. Every signed-in user can read it; changing it requires administrator privileges

**GET Response / POST Request:**
```json
{
  "propertyName": "Example House",
  "propertyAddress": "Example Street 1\n12345 Example Town",
  "customerName": "Jane Doe"
}
```

**Settings:**

- `propertyName` - Name of the property or site (at most 80 bytes)
- `propertyAddress` - Address of the property, may have several lines (at most 200 bytes)
- `customerName` - Name of the customer or owner (at most 80 bytes)

All fields are strings, empty by default. A POST may carry any subset of these fields; fields that are left out keep their value, longer values are cut off (UTF-8: a character can take more than one byte).

**POST Response:** 200 OK with updated settings

---

### Home Assistant Settings

#### `/rest/haSettings`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** Configure Home Assistant MQTT Discovery integration and device identity

**GET Response / POST Request:**
```json
{
  "enabled": true,
  "discovery_prefix": "homeassistant/",
  "device_name": "Genius Gateway",
  "manufacturer": "Genius Gateway Project",
  "model": "Genius Gateway",
  "rename_entity_ids": false
}
```

**Settings:**

- `enabled` - Enable Home Assistant MQTT auto-discovery
- `discovery_prefix` - MQTT Discovery prefix (must match Home Assistant `discovery_prefix`, default `homeassistant/`). Checked like the topics of [`/rest/alarm-publishing`](#restalarm-publishing), but it may end with `/`; an invalid prefix is refused with 400
- `device_name` - Device name shown in Home Assistant; empty string falls back to the firmware name
- `manufacturer` - Manufacturer label shown in Home Assistant device info
- `model` - Model label shown in Home Assistant device info
- `rename_entity_ids` - Opt-in (default `false`). Name detectors after their location in Home Assistant and let their entity IDs follow it: every detector gets explicit entity IDs, and a changed location removes and re-creates that detector's entities under the new IDs. Switching the option on renames all detectors at once

**POST Response:** 200 OK with updated settings; if MQTT is connected, updated discovery messages are published immediately. The response does not wait for an entity-ID rename - its progress is reported through the [`ha-entity-rename`](websocket-api.md#ha-entity-rename) WebSocket event

---

### Alarm Control

#### `/rest/end-alarms`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** End all active alarms and optionally block the smoke detectors whose alarm was ended. Since v1.6.2 only these detectors are blocked; an alarm of any other detector is raised as usual. A blocked detector whose alarm still lasts when the blocking time is over raises it then. The remaining time is reported with the [`rem-alarm-block-time`](websocket-api.md#rem-alarm-block-time) WebSocket event
- **Request:**
```json
{
  "alarmBlockingTime": 300
}
```
- `alarmBlockingTime` - Required. Seconds to block the ended alarms, at most 3600 (0 = no blocking). Nothing is blocked if no alarm was active

**Response:** 200 OK, 400 if `alarmBlockingTime` is missing, not an unsigned integer or above 3600
```json
{
  "success": true
}
```

---

#### `/rest/end-alarmblocking`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Immediately end alarm blocking period. A blocked detector whose alarm still lasts raises it now

**Request:** Empty body or `{}`

**Response:**
```json
{
  "success": true
}
```

---

### Signal Probe

The [Signal Probe](../features/device-management.md#finding-smoke-detectors) surveys which radio modules the gateway reaches directly. A survey sends two sweeps and listens for about 30 seconds after each; it takes about a minute. Its progress and result are reported with the [`config-check-probe`](websocket-api.md#config-check-probe) WebSocket event.

#### `/rest/config-check-probe`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Start a survey

**Request:** No body

**Response:** 202 Accepted with the id of the survey and its full duration in milliseconds; 409 if the radio is not ready or [switched off](#restcc1101radio), a survey is already running or the radio is busy transmitting
```json
{
  "success": true,
  "sweepId": 4,
  "windowMs": 63100
}
```

---

#### `/rest/config-check-probe/stop`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Finish the running survey now, within about 250 ms. It ends like a full survey - the signal strength of the registered modules that answered is stored, the result is sent with `phase` `done` and `stopped: true` - except that registered modules that did not answer are not marked as out of range

**Request:** No body

**Response:** 200 OK with `{"success": true}`, also when no survey runs

---

#### `/rest/config-check-probe/cancel`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Abort the running survey: the answers heard so far are discarded, nothing is stored, no further sweep is sent. The event is sent with `phase` `cancelled` instead of `done`

**Request:** No body

**Response:** 200 OK with `{"success": true}`, also when no survey runs

---

#### `/rest/config-check-probe/discovered`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** The radio modules that answered the last finished survey but are not registered. Kept in memory until the next survey finishes; empty after a restart

**Response:**
```json
{
  "sweepId": 4,
  "active": false,
  "discovered": [
    {
      "sn": 87654321,
      "rssi": -71,
      "lineId": 123456789,
      "status": 0,
      "groupLine": 3,
      "gwRssi": -66
    }
  ]
}
```

- `sweepId` - Id of the latest survey; `active` - whether it is still running
- `sn` - Serial number of the radio module
- `rssi` - Best signal strength of its answers in dBm
- `lineId` - Alarm line the module belongs to
- `status` - Status byte of its answer, as received
- `groupLine` - A byte of its answer, as received. Not the line setting of the module: FM Basis X modules, all set to A.0, send 40 or 41
- `gwRssi` - Best signal strength in dBm at which the module heard the Signal Probe, as its answers tell; missing if they do not tell

Registered modules are not listed here: their signal strength is stored in the device list (`radioModule.rssi`, `radioModule.lastRangeTest`; `rssi` 0 = included in a survey but did not answer).

---

### Radio Survey

The [Radio Survey](../features/radio-survey.md) keeps which radio modules hear each other and how well the gateway hears them, taken from the packets the modules exchange after the start of a line test and from the answers to a [Signal Probe](#signal-probe). A discovery runs both: a Signal Probe, then the line tests of the alarm lines the user chooses. Its progress and changes of the survey are reported with the [`radio-survey`](websocket-api.md#radio-survey) WebSocket event.

#### `/rest/radio-survey`
- **Method:** GET
- **Auth:** 🛡️ Admin
- **Description:** The survey: radio modules, who hears whom, the arrangement of the map, the last line test of each alarm line and the discovery

**Response:**
```json
{
  "version": 1,
  "locked": false,
  "modules": [
    {
      "sn": 87654321,
      "line": 123456789,
      "code": 3,
      "rssi": -62,
      "rssiTime": 1765540800,
      "gwRssi": -57,
      "gwRssiTime": 1765540740,
      "seen": 1765540800,
      "asked": 1,
      "hears": [[87654322, 1765540795, 1], [87654323, 1765540797, 3]],
      "misses": [[87654324, 1765537200]]
    }
  ],
  "positions": [{ "sn": 87654321, "x": 140, "y": -85 }],
  "runs": [{ "line": 123456789, "time": 1765540860, "modules": 7, "links": 30 }],
  "full": false,
  "limits": { "modules": 128, "links": 2048 },
  "discovery": { "id": 0, "step": "idle" }
}
```

- `locked` - The arrangement of the map is locked against dragging
- `modules` - Every radio module the survey holds, registered or not
    - `sn` - Serial number of the radio module
    - `line` - Alarm line ID of the module; missing if not known. Taken from the packets of the module, and from a line test of a discovery: a module that asks who hears it during the test, or whose question is answered, belongs to the alarm line under test. A module that only answers may belong to another installation
    - `code` - Line setting of the module as line code, `letter << 4 | number`; missing if not known
    - `rssi`, `rssiTime` - Signal strength in dBm at which the gateway heard the module, and when (Unix time); missing if the gateway never heard it directly
    - `gwRssi`, `gwRssiTime` - The other direction: signal strength in dBm at which the module heard a [Signal Probe](#signal-probe) of the gateway, as its answer told, and when (Unix time); missing if it never answered one of this gateway. Forgotten together with `rssi`
    - `seen` - When the module was last heard or reported by another one (Unix time; 0 if the gateway had no time then, or if the module is only known from a report that it is missing)
    - `asked` - How often the module asked who hears it in the last line test of its alarm line; missing if it was not heard asking
    - `hears` - The modules this module hears, as `[serial number, Unix time, source]`. The source tells what the link is known from, as a sum of `1` - the module answered the other one's question after the start of a test, `2` - it passed a packet on that it received from the other one itself, `4` - it confirmed in the radio link supervision that it hears the other one
    - `misses` - The modules this module reported as missing in the radio link supervision, as `[serial number, Unix time]`; left out if there are none. A module is listed in `hears` or in `misses`, never in both: the report ends the link, and a later packet that tells the module is heard again ends the report
- `positions` - Places on the map set by hand, in map units; the gateway itself has the serial number 4294967294
- `runs` - The last line test of each alarm line that a discovery ran to its end: `line`, `time` of its end, the radio modules of the line and the "hears" entries heard during it
- `full` - Something was not kept since the start of the gateway because the survey holds its maximum, given in `limits`
- `openTest` - A line test a discovery started and could not end: `line`, `code` (the line setting it was sent with) and `time` of its start. Left out if there is none; kept over a restart of the gateway
- `discovery` - The discovery under way or the result of the last one, as in the [`radio-survey`](websocket-api.md#radio-survey) event. The result is kept over a restart of the gateway until it is put away

---

#### `/rest/radio-survey/discovery`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Start a discovery. With `{}` it starts with a [Signal Probe](#signal-probe) and then waits up to 10 minutes for the choice of the alarm lines to test (`/rest/radio-survey/discovery/lines`). With `lines` it tests these alarm lines at once, without a Signal Probe. Each line test runs 90 seconds and is ended by the gateway; the smoke detectors of the line signal the test audibly. A line test that ran its full time replaces what earlier tests and Signal Probes said about the line
- **Note:** An alarm stops the discovery at once. The end of a running line test is then sent once the alarm is over, if the smoke detectors may still be in the test (about 15 minutes after its start)

**Request:**
```json
{ "lines": [123456789] }
```

- `lines` - Optional: up to 16 alarm lines to test. Registered alarm lines only: a line the gateway only heard has to be [adopted](#restalarm-linesadopt) first

**Response:** 202 Accepted with `{"success": true, "id": 3}`; 400 for a body that is not an object or alarm lines that make no sense; 409 with a `reason` for an alarm line that is not registered, or if the radio is not ready or [switched off](#restcc1101radio), a smoke detector is alarming, a Signal Probe is running, an alarm line is being adopted or a discovery is already running

---

#### `/rest/radio-survey/discovery/lines`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** The alarm lines a discovery tests after its Signal Probe, in this order. An empty list ends the discovery after the Signal Probe

**Request:**
```json
{ "lines": [123456789, 987654321] }
```

**Response:** 200 OK with `{"success": true}`; 400 as for `/rest/radio-survey/discovery`; 409 for an alarm line that is not registered or if no discovery waits for the choice

---

#### `/rest/radio-survey/discovery/cancel`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** End the discovery now. A running line test is ended on air at once; what it heard is kept but replaces nothing. The lines not tested yet are skipped

**Request:** No body

**Response:** 200 OK with `{"success": true}`, also when no discovery runs

---

#### `/rest/radio-survey/discovery/end-test`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Send the end of a line test that the last discovery started and could not end - the radio was switched off, an alarm lasted, or the gateway restarted during the test

**Request:**
```json
{ "lineId": 123456789 }
```

**Response:** 200 OK with `{"success": true}`; 400 without `lineId`; 404 if the last discovery left no such test open; 409 with a `reason` while a discovery runs, a smoke detector is alarming, or the radio is not ready, switched off or busy transmitting

---

#### `/rest/radio-survey/discovery/dismiss`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Put the result of the last discovery away: `discovery` goes back to `idle`. A line test that was not ended is no longer offered to be ended

**Request:** No body

**Response:** 200 OK with `{"success": true}`; 409 while a discovery runs

---
#### `/rest/radio-survey/positions`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Store places on the map and the lock. Every field is optional; places that are not named keep their value

**Request:**
```json
{
  "positions": [{ "sn": 87654321, "x": 140, "y": -85 }],
  "locked": true,
  "reset": false
}
```

- `positions` - Places to set, at most 160 in one request. `x` and `y` are whole numbers from -32768 to 32767
- `locked` - Lock or unlock the arrangement
- `reset` - `true` discards every stored place before `positions` is applied

**Response:** 200 OK with `{"success": true}`; 400 for a body that is not an object or holds more than 160 places; 507 if there is no room for another place (160 are kept)

---

#### `/rest/radio-survey/clear`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Forget every radio module, link and line test of the survey. The arrangement of the map stays

**Request:** No body

**Response:** 200 OK with `{"success": true}`; 409 while a discovery runs

---

#### `/rest/radio-survey/forget`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Forget one radio module, with its links and its place on the map. With the last radio module of an alarm line the line test of that line is forgotten as well. The module is taken up again when it is heard again

**Request:**
```json
{ "sn": 87654322 }
```

**Response:** 200 OK with `{"success": true}`; 400 without `sn`; 404 if the survey does not hold the module

---

### CC1101 Radio Controller

#### `/rest/cc1101/state`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** Read the state register of the CC1101 radio transceiver
- **Response:**
```json
{
  "state_success": true,
  "state": 13
}
```

- `state_success` - `false` if the state could not be read: the radio is not set up, GDO0 is high (a packet is being received or sent) or RX monitoring is off
- `state` - Value of the CC1101 MARCSTATE register (e.g. 1 = IDLE, 13 = RX, 19 = TX); -1 while the radio is not set up, 255 if it could not be read

---

#### `/rest/cc1101/rx`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Force CC1101 into RX (receive) state

**Response:** 200 OK without body, 409 while the [radio is switched off](#restcc1101radio), 500 if the command failed (e.g. the radio is not set up)

---

#### `/rest/cc1101/status`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** Set-up state of the radio. Changes are announced with the [`cc1101_status`](websocket-api.md#cc1101_status) WebSocket event
- **Response:**
```json
{
  "state": "ok",
  "mode": "rx",
  "configured": true,
  "offRemaining": 0
}
```

- `state` - `unconfigured` (no valid pin set), `initializing`, `ok` or `error` (the radio could not be set up with the configured pins)
- `mode` - `off` while the radio is [switched off](#restcc1101radio), `tx` while the gateway transmits, otherwise `rx`
- `configured` - Whether a valid pin set is configured
- `offRemaining` - Seconds until a radio that is switched off comes back by itself; 0 while it is not switched off

---

#### `/rest/cc1101/statistics`
- **Method:** GET
- **Auth:** 🛡️ Admin
- **Description:** What the reception counted since the start of the gateway. The counters are kept in RAM and start at zero with every restart. The web interface shows them on the [radio page](../setup/system.md#reception)
- **Response:**
```json
{
  "uptime": 86400,
  "packets": 41250,
  "repetitions": 40980,
  "checksumErrors": 37,
  "fifoOverflows": 112,
  "receiverRestarts": 112,
  "notHandled": 0,
  "notLogged": 0
}
```

- `uptime` - Seconds the counters have been counting: the time since the start of the gateway
- `packets` - Packets read from the radio chip with a correct checksum
- `repetitions` - Of these, the packets that repeated the one before them. They are counted and handed to the logger clients, but not handled again
- `checksumErrors` - Packets read with a wrong checksum; they are dropped
- `fifoOverflows` - Times the receive buffer of the radio chip was found overflowed; what was in it is lost
- `receiverRestarts` - Times the receive buffer was emptied and the receiver started again, after an overflow, a read that failed or a receiver found stuck
- `notHandled` - Packets that were received but not handled, because the queue to the task that handles them was full
- `notLogged` - Packets that were not sent to the clients of the WebSocket logger, because the clients did not take the packets as fast as they came

---

#### `/rest/cc1101/radio`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Switch the radio off for a limited time, or on again. Off, the gateway neither receives nor transmits: no alarms and no status of the smoke detectors come in, and alarm line actions and the Signal Probe are refused. It is meant for tests in which this gateway must not react to radio traffic - see [Radio Off](../setup/system.md#radio-off). The radio comes back by itself when the time is up and with every restart; the setting is not stored
- **Request:**
```json
{
  "on": false,
  "seconds": 1800
}
```

- `on` - `false` switches the radio off, `true` on again (nothing happens if it is on)
- `seconds` - Time the radio stays off, 10 to 14400 (4 hours); 1800 if left out. Sent again while the radio is off, the time starts anew. Ignored with `on` `true`

**Response:** 200 OK with the status as in [`/rest/cc1101/status`](#restcc1101status); 400 if `on` is missing or `seconds` is not a whole number in the range; 409 with a `reason` if the radio cannot be switched off: it is not set up, it is transmitting, or a smoke detector is alarming (the end of the alarm would not be heard)

---

#### `/rest/cc1101/probe`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Test the wiring of a pin set without storing it: sets up SPI on the given pins, reads the chip id and checks that GDO0 follows. A running radio is stopped for the test and set up again with the stored pins afterwards
- **Request:**
```json
{
  "csn": 5,
  "miso": 8,
  "mosi": 9,
  "sck": 7,
  "gdo0": 6,
  "spi_host": 1
}
```
- `spi_host` - Optional, default 1 (SPI2)

**Response:** 400 if the pin set is invalid (see [`/rest/cc1101-pins`](#restcc1101-pins)) or the test could not run, otherwise 200 OK with the result:
```json
{
  "success": true,
  "spi_ok": true,
  "chip_detected": true,
  "gdo0_ok": true,
  "partnum": 0,
  "version": 20
}
```

- `spi_ok` - SPI could be set up on the pins
- `chip_detected` - The chip answered with PARTNUM 0 and VERSION 20 (SCK, MOSI, MISO and CSn are wired correctly)
- `gdo0_ok` - GDO0 followed the levels set on the chip (only tested when the chip was detected)
- `partnum`, `version` - Register values as read

---

#### `/rest/cc1101-pins`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** Pin configuration of the CC1101. A changed configuration is stored and the radio is set up again with it right away, without a restart. Without a stored configuration, a board with pin presets starts with its first preset (see [`/rest/cc1101/pin-profile`](#restcc1101pin-profile)); any other build starts unconfigured

**GET Response / POST Request:**
```json
{
  "csn": 5,
  "miso": 8,
  "mosi": 9,
  "sck": 7,
  "gdo0": 6,
  "spi_host": 1,
  "configured": true
}
```

- `csn`, `miso`, `mosi`, `sck`, `gdo0` - GPIO numbers; -1 = not set
- `spi_host` - SPI host: 1 (SPI2) or 2 (SPI3)
- `configured` - Read-only: `true` if the pin set is valid - all five pins set, distinct and valid GPIOs, CSn, MOSI and SCK output-capable, `spi_host` 1 or 2. A value sent by a client is ignored

A POST may carry any subset of the pins; pins that are left out keep their value. An invalid set is stored too, but leaves the radio unconfigured.

**POST Response:** 200 OK with updated settings

---

#### `/rest/cc1101/pin-profile`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** Board name and the pin presets known for it (empty list for a board without presets)
- **Response:**
```json
{
  "label": "GG-1.0",
  "presets": [
    {
      "name": "GG v1.0",
      "pins": { "csn": 5, "miso": 8, "mosi": 9, "sck": 7, "gdo0": 6, "spi_host": 1 }
    }
  ]
}
```

- `label` - Hardware version of the board, or the build target if the build has none

---

#### `/rest/cc1101/valid-pins`
- **Method:** GET
- **Auth:** 🛡️ Admin
- **Description:** All GPIOs of the chip, for choosing a custom pin set
- **Response:**
```json
{
  "gpios": [
    { "num": 0, "label": "GPIO 0", "input": true, "output": true, "reserved": false, "strapping": true }
  ]
}
```

- `output` - Usable as output (CSn, MOSI, SCK)
- `reserved` - Used by the board itself (USB, flash and PSRAM); the web interface does not offer it
- `strapping` - Strapping pin; the web interface allows it with a warning

---

### WebSocket Logger

#### `/rest/wslogger`
- **Methods:** GET, POST
- **Auth:** GET 🔒 User, POST 🛡️ Admin
- **Description:** Configure WebSocket logger settings. Every signed-in user can read the setting; since v1.6.2 changing it requires administrator privileges

**GET Response:**
```json
{
  "wsLoggerEnabled": true,
  "accessTokenSet": false
}
```

- `accessTokenSet` - whether there is a [logger token](#restwsloggertoken). The token itself is not part of the settings

**POST Request:**
```json
{
  "wsLoggerEnabled": true
}
```

**POST Response:** 200 OK with updated settings. Switching the logger off disconnects the clients that are still connected.

#### `/rest/wslogger/token`
- **Methods:** GET, POST, DELETE
- **Auth:** 🛡️ Admin
- **Description:** The logger token, with which a tool without a login connects to [`/ws/logger`](websocket-api.md#wslogger-packet-stream). There is one token or none. POST makes up a new one, which replaces the present one; DELETE revokes it. Both disconnect the clients that connected with the token before

**Response (all methods):**
```json
{
  "token": "5f1c0a9e3b7d42e8a6c1d09f4b2e7a35"
}
```

- `token` - 32 hexadecimal digits; empty if there is none (always after DELETE)

#### `/rest/wslogger/clients`
- **Methods:** GET
- **Auth:** 🛡️ Admin
- **Description:** Clients connected to the WebSocket logger right now, with the age of their connection and what was sent to them

**GET Response:**
```json
{
  "enabled": true,
  "clients": [
    {
      "id": 58,
      "address": "192.168.178.50",
      "port": 52144,
      "name": "packet-visualizer",
      "userAgent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ...",
      "user": "admin",
      "connectedMs": 754210,
      "packets": 1460,
      "bytes": 116800
    }
  ]
}
```

| Field | Description |
|-------|-------------|
| `id` | Socket of the connection, unique while it is open |
| `address`, `port` | Remote IP address and port |
| `name` | Name the client gave itself with `?client=...` (missing if none) |
| `userAgent` | User-Agent of the connection request, shortened to 160 characters (missing if none) |
| `user` | User whose access token the client connected with (missing for a client with the logger token) |
| `loggerToken` | `true` for a client that connected with the logger token (missing otherwise) |
| `connectedMs` | Age of the connection in milliseconds - needs no clock on the gateway |
| `packets` | Radio packets sent to the client, every repetition counted |
| `bytes` | Data of these packets in bytes (80 per packet) |

---

### Packet Visualizer

#### `/rest/packet-visualizer`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** Configure packet visualizer display settings

**GET Response / POST Request:**
```json
{
  "showDetails": true,
  "showMetadata": true
}
```

**POST Response:** 200 OK with updated settings

---

### Migrations

#### `/rest/migrations`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** List every registered config migration with its resolved state. See [Migrations](../setup/system.md#migrations) for the user-facing overview.

**Response:**
```json
{
  "migrations": [
    {
      "id": "v1.3-split-mqtt-settings-ha",
      "state": "applied",
      "phase": "pre",
      "order": 10,
      "onFailure": "retryNextBoot",
      "maxAttempts": 3,
      "appliedAt": "1.4.0-20260527.113231"
    },
    {
      "id": "v1.3-split-mqtt-settings-alarm",
      "state": "notApplicable",
      "phase": "pre",
      "order": 11,
      "onFailure": "retryNextBoot",
      "maxAttempts": 3
    },
    {
      "id": "v1.4-rewrite-devices",
      "state": "failed",
      "phase": "pre",
      "order": 20,
      "onFailure": "skipAfterRetries",
      "maxAttempts": 3,
      "attempts": 2,
      "lastError": "apply returned false"
    }
  ]
}
```

**State values:**

- `applied` - ran successfully (`appliedAt` carries the firmware version at apply time)
- `failed` - ran but failed (`attempts` + `lastError` populated)
- `pending` - registered, never applied, `shouldRun` currently true (will run on next applicable trigger)
- `notApplicable` - registered, never applied, `shouldRun` currently false (preconditions not met for this device)

**Other fields:**

- `phase` - `pre` (runs after FS mount, before settings services load) or `post` (runs after all services have started)
- `order` - execution order within a phase (ascending); ties broken by registration order
- `onFailure` - failure policy: `abortBoot` (halt boot), `retryNextBoot` (default - retry next boot), `skipAfterRetries` (give up after `maxAttempts`)
- `maxAttempts` - only consulted for `skipAfterRetries`
- `registered: false` - present on orphan entries (persisted as applied/failed but no longer registered in the current firmware)

---

#### `/rest/migrations/retry`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Clear the migration failure list. Migrations recorded as given-up (`skipAfterRetries` past `maxAttempts`) become eligible to run again on the next reboot. No migrations run synchronously - the device must be rebooted for retries to take effect.

**Request:** Empty body or `{}`

**Response:**
```json
{
  "success": true,
  "message": "Failure records cleared. Retries take effect on next reboot."
}
```

---

## Framework Endpoints (ESP32 SvelteKit)

### Overview

| Endpoint | Method | Auth | Description |
|----------|--------|------|-------------|
| `/rest/wifiStatus` | GET | 🔒 | Get WiFi connection status |
| `/rest/wifiSettings` | GET, POST | 🛡️ | Get/update WiFi configuration |
| `/rest/scanNetworks` | GET | 🛡️ | Trigger WiFi network scan |
| `/rest/listNetworks` | GET | 🛡️ | Get network scan results |
| `/rest/apStatus` | GET | 🔒 | Get Access Point status |
| `/rest/apSettings` | GET, POST | 🛡️ | Get/update AP configuration |
| `/rest/ntpStatus` | GET | 🔒 | Get NTP sync status |
| `/rest/ntpSettings` | GET, POST | 🛡️ | Get/update NTP settings |
| `/rest/time` | POST | 🛡️ | Set system time |
| `/rest/mqttStatus` | GET | 🔒 | Get MQTT connection status |
| `/rest/mqttSettings` | GET, POST | 🛡️ | Get/update MQTT settings |
| `/rest/systemStatus` | GET | 🔒 | Get system information |
| `/rest/restart` | POST | 🛡️ | Restart device |
| `/rest/sleep` | POST | 🛡️ | Put device in deep sleep |
| `/rest/factoryReset` | POST | 🛡️ | Reset to factory defaults |
| `/rest/health` | GET | ✅ | Health check |
| `/rest/features` | GET | ✅ | Get enabled feature flags |
| `/rest/coreDump` | GET | 🛡️ | Get core dump info |
| `/rest/logSettings` | GET, POST | 🛡️ | Log level and outputs |
| `/rest/log` | GET | 🔒 | Read log lines |
| `/rest/log/status` | GET | 🛡️ | Counters of the log and state of its outputs |
| `/rest/log/file` | GET | 🔒 | Download the log files |
| `/rest/log/file` | DELETE | 🛡️ | Delete the log files |
| `/rest/signIn` | POST | ✅ | Authenticate user |
| `/rest/verifyAuthorization` | GET | 🔒 | Verify JWT token |
| `/rest/securitySettings` | GET, POST | 🛡️ | Get/update security settings |
| `/rest/generateToken` | GET | 🛡️ | Generate an access token for a user |
| `/rest/uploadFirmware` | POST | 🛡️ | Upload firmware binary |
| `/rest/downloadUpdate` | POST | 🛡️ | Download firmware update |
| `/rest/github-release` | GET | 🔒 | Get GitHub firmware releases |

---

### WiFi Management

#### `/rest/wifiStatus`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** Get current WiFi connection status. `hostname` is the host name of the gateway - it is always there, the other fields only while the gateway is connected
- **Response:**
```json
{
  "status": 0-5,
  "hostname": "genius-gateway",
  "local_ip": "192.168.1.100",
  "mac_address": "AA:BB:CC:DD:EE:FF",
  "rssi": -45,
  "ssid": "MyNetwork",
  "bssid": "AA:BB:CC:DD:EE:FF",
  "channel": 6,
  "subnet_mask": "255.255.255.0",
  "gateway_ip": "192.168.1.1",
  "dns_ip_1": "8.8.8.8",
  "dns_ip_2": "8.8.4.4"
}
```

---

#### `/rest/wifiSettings`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** Get or update WiFi configuration

**GET Response / POST Request:**
```json
{
  "wifi_networks": [
    {
      "ssid": "NetworkName",
      "password": "password123",
      "static_ip_config": false,
      "local_ip": "192.168.1.100",
      "gateway_ip": "192.168.1.1", 
      "subnet_mask": "255.255.255.0",
      "dns_ip_1": "8.8.8.8",
      "dns_ip_2": "8.8.4.4"
    }
  ],
  "hostname": "genius-gateway-aabbcc",
  "connection_mode": 0
}
```

**POST Response:** 200 OK with updated settings

---

#### `/rest/scanNetworks`
- **Method:** GET
- **Auth:** 🛡️ Admin
- **Description:** Start a WiFi network scan in the background (unless one is running)

**Response:** 202 Accepted without body. The result is read with `/rest/listNetworks`

---

#### `/rest/listNetworks`
- **Method:** GET
- **Auth:** 🛡️ Admin
- **Description:** Get results from last network scan

**Response:** 200 OK with the networks found; 202 Accepted without body while the scan is running. If there is no scan result, a scan is started and 202 is returned
```json
{
  "networks": [
    {
      "rssi": -45,
      "ssid": "NetworkName",
      "bssid": "AA:BB:CC:DD:EE:FF",
      "channel": 6,
      "encryption_type": 3
    }
  ]
}
```

---

### Access Point Management

#### `/rest/apStatus`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** Get Access Point status
- **Response:**
```json
{
  "status": 0-1,
  "ip_address": "192.168.4.1",
  "mac_address": "AA:BB:CC:DD:EE:FF",
  "station_num": 2
}
```

---

#### `/rest/apSettings`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** Get or update Access Point configuration

**GET Response / POST Request:**
```json
{
  "provision_mode": 0-2,
  "ssid": "Genius-Gateway-AP",
  "password": "password123",
  "channel": 1,
  "ssid_hidden": false,
  "max_clients": 4,
  "local_ip": "192.168.4.1",
  "gateway_ip": "192.168.4.1",
  "subnet_mask": "255.255.255.0"
}
```

**POST Response:** 200 OK with updated settings

---

### NTP (Time) Management

#### `/rest/ntpStatus`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** Get NTP synchronization status
- **Response:**
```json
{
  "status": 1,
  "utc_time": "2025-01-15T09:30:00Z",
  "local_time": "2025-01-15T10:30:00",
  "server": "time.google.com",
  "uptime": 3600
}
```

- `status` - 1 while NTP is running, 0 otherwise
- `uptime` - Seconds since the start

---

#### `/rest/ntpSettings`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** Get or update NTP settings

**GET Response / POST Request:**
```json
{
  "enabled": true,
  "server": "pool.ntp.org",
  "tz_label": "Europe/Berlin",
  "tz_format": "CET-1CEST,M3.5.0,M10.5.0/3"
}
```

**POST Response:** 200 OK with updated settings

---

#### `/rest/time`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Set the system time by hand. Accepted only while NTP is not running (switched off or no WiFi connection). There is no GET - the current time is part of [`/rest/ntpStatus`](#restntpstatus)
- **Request:**
```json
{
  "local_time": "2025-01-15T10:30:00"
}
```
- `local_time` - Local time in the configured time zone, `YYYY-MM-DDTHH:MM:SS`

**Response:** 200 OK without body, 400 while NTP is running or if `local_time` is missing or malformed

---

### MQTT Management

#### `/rest/mqttStatus`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** Get MQTT client connection status
- **Response:**
```json
{
  "enabled": true,
  "connected": true,
  "client_id": "genius-gateway",
  "disconnect_reason": 0
}
```

---

#### `/rest/mqttSettings`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** Get or update MQTT client settings

**GET Response / POST Request:**
```json
{
  "enabled": true,
  "host": "192.168.1.10",
  "port": 1883,
  "username": "mqtt_user",
  "password": "mqtt_pass",
  "client_id": "genius-gateway",
  "keep_alive": 60,
  "clean_session": true,
  "max_topic_length": 128,
  "uri": "mqtt://192.168.1.10:1883"
}
```

**POST Response:** 200 OK with updated settings

---

### System Management

#### `/rest/systemStatus`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** Get system information
- **Response:**
```json
{
  "esp_platform": "ESP32-S3",
  "max_alloc_heap": 4194304,
  "psram_size": 8388608,
  "free_psram": 6000000,
  "cpu_freq_mhz": 240,
  "free_heap": 200000,
  "sketch_size": 1500000,
  "free_sketch_space": 2500000,
  "flash_chip_size": 4194304,
  "sdk_version": "v4.4.6",
  "core_version": "2.0.14",
  "build_target": "seeed-xiao-esp32s3"
}
```

---

#### `/rest/restart`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Restart the ESP32 device

**Request:** Empty body or `{}`

**Response:** 200 OK (device restarts immediately)

---

#### `/rest/sleep`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Put device into deep sleep mode
- **Request:**
```json
{
  "duration": 3600,
  "wakeup_pin": 0,
  "wakeup_signal": 1
}
```

**Response:** 200 OK (device enters sleep mode)

---

#### `/rest/factoryReset`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Reset all settings to factory defaults

**Request:** Empty body or `{}`

**Response:** 200 OK (device resets)

---

#### `/rest/health`
- **Method:** GET
- **Auth:** ✅ Public
- **Description:** Health check endpoint for monitoring

**Response:**
```json
{
  "status": "pass"
}
```

---

#### `/rest/features`
- **Method:** GET
- **Auth:** ✅ Public
- **Description:** Get the feature flags the firmware was built with. Answers without login: the web interface reads it before sign-in
- **Response:**
```json
{
  "security": true,
  "mqtt": true,
  "ntp": true,
  "upload_firmware": true,
  "download_firmware": true,
  "sleep": false,
  "battery": false,
  "analytics": true,
  "coredump": true,
  "event_use_json": false
}
```

- `event_use_json` - `false`: the [WebSocket events](websocket-api.md#message-format) are MessagePack-encoded binary frames

---

#### `/rest/coreDump`
- **Method:** GET
- **Auth:** 🛡️ Admin
- **Description:** Retrieve the core dump of the last crash. Since v1.6.2 for administrators only: a core dump holds memory contents of the device

**Response:** 200 OK with the core dump as binary data (`application/octet-stream`), or 500 if there is none:
```json
{
  "status": "error",
  "message": "core dump not available"
}
```

---

### Log

Levels are numbers everywhere: `1` error, `2` warning, `3` info, `4` debug, `5` verbose; `0` switches an output off.

#### `/rest/logSettings`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** The level of the firmware and where the lines go. See [Log](../setup/system.md#log)

**GET Response / POST Request:**
```json
{
  "level": 3,
  "serial_level": 3,
  "file_level": 0,
  "syslog_level": 0,
  "syslog_host": "",
  "syslog_port": 514,
  "guest_level": 3,
  "max_level": 5
}
```

- `level` - what the firmware logs at all, application and libraries alike (1-5). Takes effect at once
- `serial_level` - of that, what goes to the serial port (0-5)
- `syslog_level` - ... and to the syslog server (0-5)
- `file_level` - ... and to the log files (0-5)
- `syslog_host`, `syslog_port` - name or address of the syslog server and its UDP port. A host is required while `syslog_level` is not 0
- `guest_level` - up to which level users without administrator rights read the log (0-5)
- `max_level` - read only: the highest level the firmware has log lines for - 5 unless it was built with a lower `CORE_DEBUG_LEVEL`. A higher level in a request is stored as this one

**POST Response:** 200 OK with the settings, 400 for a value out of range - nothing is changed then.

#### `/rest/log`
- **Methods:** GET
- **Auth:** 🔒 User
- **Description:** Lines of the buffer in RAM. The gateway numbers its lines from 1 after every start; a request asks for the lines after a number and gets the number to go on from. A user without administrator rights gets the lines up to the guest level

**Query Parameters:**

- `after` - number of the last line the client has; 0 or left out: from the oldest line. A number higher than the newest line (from before a restart) is taken as 0

**GET Response:**
```json
{
  "level": 3,
  "allowed": 5,
  "now": 5025310,
  "lines": [
    [412, 5018204, 3, "FSPersistence: /config/logSettings.json written by the writer task (deadline, 61 ms)."],
    [413, 5024877, 2, "HAService: publishAll() called but MQTT is not connected"]
  ],
  "next": 413,
  "more": false
}
```

- `level` - the level of the firmware
- `allowed` - the highest level the caller reads; `0`: none (`lines` is empty then)
- `now` - milliseconds since the start of the gateway, at the time of the answer
- `lines` - number, milliseconds since the start, level and text (`tag: message`) of each line. At most 200 lines per answer
- `next` - the `after` of the next request
- `more` - there are more lines than the answer holds: ask again

New lines are also sent as [events](websocket-api.md#log-log-guest).

#### `/rest/log/status`
- **Methods:** GET
- **Auth:** 🛡️ Admin
- **Description:** What the log counted since the start, and the state of its outputs

**GET Response:**
```json
{
  "active": true,
  "level": 3,
  "newest": 413,
  "lines": [0, 3, 410, 0, 0],
  "overwritten": 0,
  "cut": 0,
  "from_isr": 0,
  "limited": 0,
  "serial": { "skipped": 0 },
  "file": { "files": 2, "bytes": 81250, "max_bytes": 524288, "writes": 14, "dropped": 0, "lines": 742, "errors": 0, "warnings": 3, "since": "2026-12-11 10:31:48.123", "rotating": false },
  "syslog": { "address": "192.168.178.20", "sent": 413, "dropped": 0 },
  "event_lines": 120
}
```

- `newest` - number of the newest line
- `lines` - lines stored, by level: error, warning, info, debug, verbose
- `overwritten` - lines the full buffer gave up for new ones
- `cut` - lines longer than 255 characters, stored without their end
- `from_isr`, `limited` - lines that were not stored: logged in an interrupt handler, or details of a library logged while the log itself was being sent or written
- `serial.skipped` - lines the buffer gave up before the serial port took them
- `file` - number and size of the log files, the size they may reach, blocks written and lines that did not reach a file - they came faster than they could be written (the file holds a line that says how many are missing where), or a write failed; counted anew when the files are deleted. `lines` - lines the files hold, `errors` and `warnings` - how many of them are of these levels (all three missing for some seconds after a start, while the gateway counts what it found); `since` - time of the oldest of them as written in the file, empty without files; `rotating` - the files reached their size, the oldest lines make room for new ones
- `syslog` - the address the messages go to (empty: none found yet), messages sent and messages the network did not take
- `event_lines` - lines sent as events

The same is sent as the event [`log-status`](websocket-api.md#log-status) every 3 seconds.

#### `/rest/log/file`
- **Methods:** GET, DELETE
- **Auth:** GET 🔒 User, DELETE 🛡️ Admin
- **Description:** GET downloads all log files as one text (`text/plain`), oldest line first, including the lines not written yet. A user without administrator rights gets the lines up to the guest level, or 403 if reading is switched off for guests. DELETE removes the files

**GET Response:** one line per log line - level, time of day (or seconds since the start while the clock was not set) and text:
```
I (2026-12-11 10:31:48.123) FSPersistence: /config/logSettings.json written by the writer task (deadline, 61 ms).
W (+12.345) HAService: publishAll() called but MQTT is not connected
```

---

### Security & Authentication

#### `/rest/signIn`
- **Method:** POST
- **Auth:** ✅ Public
- **Description:** Authenticate and receive JWT token
- **Request:**
```json
{
  "username": "admin",
  "password": "admin_password"
}
```
- **Response:**
```json
{
  "access_token": "eyJhbGc...",
  "token_type": "Bearer",
  "expires_in": 3600
}
```

---

#### `/rest/verifyAuthorization`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** Verify current JWT token is valid

**Response:** 
```json
{
  "valid": true
}
```
or 401 Unauthorized if invalid

---

#### `/rest/securitySettings`
- **Methods:** GET, POST
- **Auth:** 🛡️ Admin
- **Description:** Get or update security settings (users, JWT secret)

**GET Response / POST Request:**
```json
{
  "users": [
    {
      "username": "admin",
      "password": "hashed_password",
      "admin": true
    }
  ],
  "jwt_secret": "random_secret_key"
}
```

**POST Response:** 200 OK with updated settings

---

#### `/rest/generateToken`
- **Method:** GET
- **Auth:** 🛡️ Admin
- **Description:** Generate an access token for a user, without that user's password. The token is what a sign-in of the user returns: it carries the user's rights and - like every access token - has no expiry date. It ends when the password of the user changes, when the user is deleted or loses or gains the administrator right, and when the JWT secret changes
- **Query Parameter:** `username` - Name of the user the token is for

**Response:** 200 OK with the token; 400 without `username`; 401 if there is no such user
```json
{
  "token": "newly_generated_token_string"
}
```

---

### Firmware Management

#### `/rest/uploadFirmware`
- **Method:** POST (multipart/form-data)
- **Auth:** 🛡️ Admin
- **Description:** Upload new firmware binary for OTA update

**Request:** Multipart form-data with firmware file in `firmware` field

**Response:**
```json
{
  "success": true
}
```

---

#### `/rest/downloadUpdate`
- **Method:** POST
- **Auth:** 🛡️ Admin
- **Description:** Download and install firmware update from URL

**Request:**
```json
{
  "download_url": "https://example.com/firmware.bin"
}
```

**Response:** 200 OK without body when the update has started, 500 if it could not be started. The progress is reported with the [`otastatus`](websocket-api.md#otastatus) WebSocket event

---

#### `/rest/github-release`
- **Method:** GET
- **Auth:** 🔒 User
- **Description:** Query GitHub for published firmware releases. Behaviour depends on the `all` query parameter.

---

##### Without `?all=true` - latest release check

Returns metadata about the single latest GitHub release and whether it is newer than the currently running firmware. Used by the update indicator.

**Request:** `GET /rest/github-release`

**Response (success):**
```json
{
  "success": true,
  "tag_name": "1.2.0",
  "version": "1.2.0",
  "download_url": "https://github.com/.../Genius-Gateway_seeed-xiao-esp32s3_1-2-0.bin",
  "current_version": "1.1.1",
  "build_target": "seeed-xiao-esp32s3",
  "update_available": true
}
```

**Response (failure):**
```json
{
  "success": false,
  "error": "GitHub's limit of requests is used up - it answers again later",
  "error_code": "rate_limited",
  "retry_at": 1796158800,
  "current_version": "1.1.1",
  "build_target": "seeed-xiao-esp32s3"
}
```

- `error` - A sentence for the user
- `error_code` - Why the gateway got no release from GitHub:
    - `unreachable` - No connection to GitHub: no internet, DNS, a firewall
    - `rate_limited` - GitHub answered, but its limit of requests is used up. Without a login GitHub answers 60 requests an hour per public IP address, shared by everything behind that address
    - `refused` - GitHub answered with another HTTP error
    - `bad_answer` - GitHub answered, but the answer was cut off or could not be read
- `retry_at` - Only with `rate_limited`, and only if GitHub told it: the Unix time from which it answers again

A list that could not be fetched (`?all=true`) fails with the same fields, without `current_version` and `build_target`.

---

##### With `?all=true` - full release list

Returns all releases, each filtered to only their `.bin` assets. The response is wrapped in an envelope that also carries the device's build target so the frontend can perform client-side compatibility filtering without a separate round-trip.

**Request:** `GET /rest/github-release?all=true`

**Response (success):**
```json
{
  "build_target": "seeed-xiao-esp32s3",
  "releases": [
    {
      "tag_name": "1.2.0",
      "name": "Genius Gateway 1.2.0",
      "html_url": "https://github.com/owner/repo/releases/tag/1.2.0",
      "published_at": "2025-06-01T12:00:00Z",
      "prerelease": false,
      "breaking": [
        "**Setting X was removed.** Use setting Y instead."
      ],
      "assets": [
        {
          "name": "Genius-Gateway_seeed-xiao-esp32s3_1-2-0.bin",
          "browser_download_url": "https://github.com/.../Genius-Gateway_seeed-xiao-esp32s3_1-2-0.bin"
        }
      ]
    }
  ]
}
```

- `breaking` - The breaking changes the release notes name, one Markdown text per change; an empty list if there is none. They are the GitHub alerts of the kind CAUTION of the release notes, without the quote marks (see [Release Notes](../development/release-notes.md)). At most eight per release, each up to 2,000 characters. The web interface shows them before an update - those of the chosen release and of every release in between

**Response (failure):**
```json
{
  "success": false,
  "error": "Failed to query GitHub API for all releases"
}
```
