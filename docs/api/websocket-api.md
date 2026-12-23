# WebSocket API Documentation

## Introduction

This document describes the WebSocket endpoints for the Genius Gateway. The gateway provides real-time communication through WebSocket connections for event streaming and packet logging.

### Common Connection Requirements

- **Protocol:** WebSocket (ws:// or wss://)
- **Authentication:** Via JWT token (see Authorization Levels below)

### Authorization Levels
- **🔒 User** - Requires valid JWT token of any user (event subscriptions)

### Authentication

Both endpoints take a token in one of two ways:

1. **Query parameter:** `?access_token=<token>` - the way for a browser, whose WebSocket API cannot set headers
2. **Header:** `Authorization: Bearer <token>`

`/ws/events` takes the JWT token of a user (from [`POST /rest/signIn`](http-api.md#restsignin)). `/ws/logger` takes the JWT token of any user as well, or the [logger token](#logger-token) of the gateway.

Without a valid token the gateway answers the WebSocket handshake with `403 Forbidden`.

---

## WebSocket Endpoints

### Overview

| Endpoint | Auth | Description |
|----------|------|-------------|
| `/ws/events` | 🔒 | Real-time event stream for system and application events |
| `/ws/logger` | 🔒 or logger token | Real-time RF packet stream from CC1101 radio |

---

## `/ws/events` - Event Stream

### Connection Details

- **URL:** `/ws/events`
- **Auth:** 🔒 User - every signed-in user may subscribe to every event
- **Description:** Subscribe to real-time system and application events. A client subscribes to the events it needs and gets a message for each of them.

### Connection Flow

1. **Connect** - Establish the WebSocket connection with the token
2. **Subscribe** - Send a subscribe message for each event wanted
3. **Receive** - Get the event messages
4. **Unsubscribe** - Optionally unsubscribe from events
5. **Disconnect** - Close the connection when done; its subscriptions end with it

### Message Format

The firmware is built without `EVENT_USE_JSON` (see `event_use_json` in [`/rest/features`](http-api.md#restfeatures)): every message, in both directions, is a [MessagePack](https://msgpack.org/)-encoded map in a **binary** frame. Text frames sent by a client are ignored. For readability, the messages are shown as JSON in this document.

#### Subscribe to Event (Client → Server)
```json
{
  "event": "subscribe",
  "data": "alarm"
}
```

`data` is the name of the event. Any signed-in user may subscribe to any event; without a valid token the connection gets no events. A subscription to an event the firmware does not have is ignored, without an answer. Some events send their current state to a new subscriber right away (noted with the event); all others are only sent when something happens.

#### Unsubscribe from Event (Client → Server)
```json
{
  "event": "unsubscribe",
  "data": "alarm"
}
```

#### Event Message (Server → Client)
```json
{
  "event": "alarm",
  "data": {
    "isAlarming": false
  }
}
```

---

## Framework Events (ESP32 SvelteKit)

### `rssi`
WiFi signal strength

**Update Frequency:** Every second

**Data Format:**
```json
{
  "event": "rssi",
  "data": {
    "rssi": -45,
    "ssid": "MyNetwork"
  }
}
```

**Fields:**

- `rssi` - Signal strength in dBm (0 without a connection)
- `ssid` - Network the gateway is connected to, `disconnected` without a connection

---

### `reconnect`
WiFi reconnection notice

**Trigger:** The WiFi settings were changed (`POST /rest/wifiSettings`). The gateway connects again with the new settings after `delay_ms`

**Data Format:**
```json
{
  "event": "reconnect",
  "data": {
    "delay_ms": 1000
  }
}
```

---

### `analytics`
Memory, file system and chip temperature

**Update Frequency:** About every 2 seconds

**Data Format:**
```json
{
  "event": "analytics",
  "data": {
    "uptime": 3600,
    "free_heap": 180000,
    "used_heap": 140000,
    "total_heap": 320000,
    "min_free_heap": 150000,
    "max_alloc_heap": 110000,
    "fs_used": 81920,
    "fs_total": 1441792,
    "core_temp": 45.2,
    "free_psram": 8000000,
    "used_psram": 380000,
    "psram_size": 8380000
  }
}
```

**Fields:**

- `uptime` - Seconds since the start
- `free_heap`, `used_heap`, `total_heap` - Internal heap in bytes
- `min_free_heap` - Lowest free heap since the start (bytes)
- `max_alloc_heap` - Largest block that can be allocated (bytes)
- `fs_used`, `fs_total` - File system in bytes
- `core_temp` - Chip temperature in °C
- `free_psram`, `used_psram`, `psram_size` - PSRAM in bytes; only on boards with PSRAM

---

### `otastatus`
Firmware update progress

**Trigger:** During a firmware update - uploaded ([`/rest/uploadFirmware`](http-api.md#restuploadfirmware)), downloaded ([`/rest/downloadUpdate`](http-api.md#restdownloadupdate)) or started from Home Assistant

**Data Format:**
```json
{
  "event": "otastatus",
  "data": {
    "status": "progress",
    "progress": 45,
    "bytes_written": 921600,
    "total_bytes": 2048000
  }
}
```

**Fields:**

- `status` - `preparing`, `progress`, `finished` or `error`
- `progress` - Progress in percent (0-100)
- `bytes_written`, `total_bytes` - Bytes written so far and size of the image; with `progress`, not always with the other states
- `error` - Error message, with `status` `error`

---

### `app_version`
Version of the firmware and its web interface

**Trigger:** Sent once to a new subscriber, never again. The web interface compares it with its own version to detect that it is outdated after a firmware update

**Data Format:**
```json
{
  "event": "app_version",
  "data": {
    "version": "1.6.2-20261129.120000"
  }
}
```

---

### `features`
Feature flags

**Trigger:** When a client subscribes (sent to that client) and when the firmware changes a flag at runtime (sent to all subscribers). The `data` are the flags as [`GET /rest/features`](http-api.md#restfeatures) returns them. Up to v1.7.0 the `data` was empty (`null`) and the answer to a subscription went to all subscribers

---

### `notification`
Notices for the web interface

**Data Format:**
```json
{
  "event": "notification",
  "data": {
    "type": "info",
    "message": "Notification message"
  }
}
```

- `type` - `error`, `warning`, `info` or `success`

The event is registered, but the firmware currently sends none.

---

### `log`, `log-guest` {#log-log-guest}
New log lines

**Trigger:** A few times per second while lines are logged. `log` is for administrators only and holds every line; `log-guest` is for every signed-in user and holds the lines up to the guest level ([`/rest/logSettings`](http-api.md#restlogsettings)). The subscription of a user without administrator rights to `log` is ignored.

**Data Format:**
```json
{
  "event": "log",
  "data": {
    "prev": 411,
    "last": 413,
    "now": 5025310,
    "lines": [
      [412, 5018204, 3, "FSPersistence: /config/logSettings.json written by the writer task (deadline, 61 ms)."],
      [413, 5024877, 2, "HAService: publishAll() called but MQTT is not connected"]
    ]
  }
}
```

- `lines` - as in [`GET /rest/log`](http-api.md#restlog): number, milliseconds since the start, level, text
- `prev`, `last` - the event covers the lines after number `prev` up to `last`. A client whose last line is older than `prev` missed lines - it subscribed later or was disconnected - and fetches them with `GET /rest/log?after=<its number>`
- `now` - milliseconds since the start of the gateway. A value lower than the one before means the gateway restarted and counts its lines from 1 again

Lines the buffer of the gateway held before the subscription come from `GET /rest/log`.

---

### `log-status`
State of the log and its outputs

**Trigger:** Every 3 seconds, for administrators only (the subscription of another user is ignored). The Log page shows it; as an event because a request over HTTP every few seconds would fill the log at Debug, where the HTTP server logs about 80 lines per request.

**Data Format:** What [`GET /rest/log/status`](http-api.md#restlogstatus) answers.

---

## Genius Gateway Events

### `alarm`
Global alarm state notifications

**Trigger:** The alarm of a smoke detector starts or ends (received over the air), alarms are ended with [`POST /rest/end-alarms`](http-api.md#restend-alarms), or a blocked alarm that still lasts is raised when the blocking time is over. Not sent on subscribe: the alarm state of each smoke detector is part of the device list (`isAlarming`, see [`/rest/gateway-devices`](http-api.md#device-management))

**Data Format:**
```json
{
  "event": "alarm",
  "data": {
    "isAlarming": true
  }
}
```

**Fields:**

- `isAlarming` - `true` while at least one registered smoke detector alarms

---

### `device-status`
Smoke detector status summary (battery low, faults)

**Trigger:** A smoke detector's status flags change - a [status change](../reverse-engineering/protocol-analysis.md#status-change) received over the air, or a manual status reset. Repeated copies of the same change (mesh forwarding) trigger it only once.

**Data Format:**
```json
{
  "event": "device-status",
  "data": {
    "numFaulty": 1,
    "numBatteryLow": 1
  }
}
```

**Fields:**

- `numFaulty` - Number of smoke detectors with at least one active fault (battery low, device fault, radio link fault, dismounted)
- `numBatteryLow` - Number of smoke detectors reporting a low battery

The per-device status is part of the device list (`status` object, see [`/rest/gateway-devices`](http-api.md#device-management)); the web interface reloads it on this event.

---

### `new-alarm-line`
An alarm line was heard for the first time

**Trigger:** A radio packet named an alarm line the gateway did not list. The line is then part of [`GET /rest/alarm-lines`](http-api.md#restalarm-lines), as a line that is not registered (up to v1.7.0 the event told of a line that was added as a line of the gateway, see [`/rest/gateway-settings`](http-api.md#restgateway-settings))

**Data Format:**
```json
{
  "event": "new-alarm-line",
  "data": {
    "newAlarmLineId": 123456789
  }
}
```

**Fields:**

- `newAlarmLineId` - ID of the new alarm line

---

### `alarm-line-adoption`
How the [adoption](http-api.md#restalarm-linesadopt) of an alarm line goes on

**Trigger:** An adoption was started, got its proof, ran out of time or was ended

**Data Format:**
```json
{
  "event": "alarm-line-adoption",
  "data": {
    "lineId": 123456789,
    "state": "adopted",
    "secondsLeft": 0
  }
}
```

**Fields:**

- `lineId` - The alarm line
- `state` - `waiting` (started, or started anew), `adopted` (the start of a test was heard: the line is registered), `expired` (no test within the 5 minutes) or `cancelled` (ended by the user, or the line was removed meanwhile)
- `secondsLeft` - What is left of the 5 minutes with `waiting`, otherwise 0

---

### `alarm-line-action-started`
An alarm line action is being sent

**Trigger:** Every alarm line action that is started - from [`POST /rest/alarm-lines/do`](http-api.md#restalarm-linesdo) as well as from Home Assistant

**Data Format:**
```json
{
  "event": "alarm-line-action-started",
  "data": {
    "lineId": 123456789,
    "action": "line-test-start"
  }
}
```

**Fields:**

- `lineId` - ID of the alarm line
- `action` - `line-test-start`, `line-test-stop`, `fire-alarm-start`, `fire-alarm-stop` or `commissioning-start`

---

### `alarm-line-action-finished`
A transmission of the gateway has ended

**Trigger:** The transmission of an alarm line action has ended. Up to v1.7.0 it was also sent after each sweep of a [Signal Probe](#config-check-probe) survey

**Data Format:**
```json
{
  "event": "alarm-line-action-finished",
  "data": {
    "timedOut": false
  }
}
```

**Fields:**

- `timedOut` - `true` if the transmission was cancelled because no packet could be sent for 10 seconds

---

### `rem-alarm-block-time`
Remaining alarm blocking time

**Trigger:** Sent when a blocking time starts ([`POST /rest/end-alarms`](http-api.md#restend-alarms)), every second while it runs, and once with `isBlocked` `false` when it ends - by time or by [`POST /rest/end-alarmblocking`](http-api.md#restend-alarmblocking)

**Data Format:**
```json
{
  "event": "rem-alarm-block-time",
  "data": {
    "isBlocked": true,
    "remainingBlockingTimeS": 285,
    "detectors": 2
  }
}
```

**Fields:**

- `isBlocked` - Current blocking state (boolean)
- `remainingBlockingTimeS` - Seconds remaining until blocking ends (0 when it has ended)
- `detectors` - Number of blocked smoke detectors (0 when it has ended). Since v1.6.2 only the smoke detectors that were alarming when the alarms were ended are blocked; a blocked detector whose alarm still lasts when the blocking ends raises it then

---

### `config-check-probe`
Progress and result of a [Signal Probe](http-api.md#signal-probe) survey

**Trigger:** One message per step of a survey; `phase` tells which:

- `started` - The survey was started (`POST /rest/config-check-probe`). Carries `sweepId` and `windowMs` (full duration in milliseconds)
- `responder` - A radio module answered for the first time in this survey. Carries `sweepId`, `known` (whether the module is registered) and `responder`
- `done` - The survey is over, after its full time or after `POST /rest/config-check-probe/stop`. Carries `sweepId`, `stopped` (`true` if it was stopped early), `responderCount`, `knownUpdated` (registered modules whose signal strength was stored), `responders` (every module that answered) and `discovered` (the modules that are not registered, as in [`GET /rest/config-check-probe/discovered`](http-api.md#restconfig-check-probediscovered))
- `cancelled` - The survey was aborted (`POST /rest/config-check-probe/cancel`). Carries `sweepId`; no `done` follows

**Data Format:**
```json
{
  "event": "config-check-probe",
  "data": {
    "phase": "done",
    "sweepId": 4,
    "stopped": false,
    "responderCount": 2,
    "knownUpdated": 1,
    "responders": [
      { "sn": 87654321, "rssi": -71, "lineId": 123456789, "status": 0, "groupLine": 3 },
      { "sn": 87654322, "rssi": -84, "lineId": 123456789, "status": 0, "groupLine": 3 }
    ],
    "discovered": [
      { "sn": 87654322, "rssi": -84, "lineId": 123456789, "status": 0, "groupLine": 3 }
    ]
  }
}
```

**Fields:** A responder has the fields of [`GET /rest/config-check-probe/discovered`](http-api.md#restconfig-check-probediscovered). With `phase` `responder`, `rssi` is the signal strength of the first answer; with `done` it is the best of all answers of the module. At most 64 modules are recorded per survey.

---

### `radio-survey`
Progress of a discovery of the [Radio Survey](http-api.md#radio-survey), and changes of the survey

**Trigger:** For administrators only, like the HTTP endpoint: the subscription of another user is ignored. `phase` tells which:

- `discovery` - A discovery ([`POST /rest/radio-survey/discovery`](http-api.md#restradio-surveydiscovery)) moved on. Sent at each step, every second during its Signal Probe and its line tests, every ten seconds while it waits for the choice of the alarm lines, and when it ends
- `changed` - The survey changed - radio modules were heard, a line test of a discovery ended, or the survey was cleared. Sent at most once in two seconds and without further fields; read the survey with [`GET /rest/radio-survey`](http-api.md#restradio-survey). During a discovery only when one of its line tests ended

**Data Format:**
```json
{
  "event": "radio-survey",
  "data": {
    "phase": "discovery",
    "discovery": {
      "id": 3,
      "step": "lines",
      "withProbe": true,
      "startedAt": 1765540800,
      "elapsedMs": 41200,
      "stepMs": 90000,
      "current": 0,
      "responders": [{ "sn": 87654321, "line": 123456789, "code": 3, "rssi": -62, "gwRssi": -57, "known": true }],
      "lines": [
        {
          "line": 123456789,
          "code": 3,
          "registered": true,
          "step": "running",
          "started": true,
          "endSent": false,
          "testLeftMs": 858800,
          "startedAt": 1765540870,
          "modules": 5,
          "others": 2,
          "links": 12
        }
      ]
    }
  }
}
```

**Fields of `discovery`:**

- `id` - Counts the discoveries since the start of the gateway
- `step` - `idle` (none, or its result was put away), `probe` (its Signal Probe), `choose` (it waits for the choice of the alarm lines), `lines` (its line tests), `alarm-wait` (an alarm stopped it; the line test is ended once the alarm is over); after its end `done`, `cancelled`, `failed`, `alarm`, or `interrupted` (the gateway restarted during a line test). With `idle` there are no other fields
- `reason` - Why it failed or stopped; with `done` if no alarm lines were chosen in time
- `withProbe` - It started with a Signal Probe; `startedAt` - its start (Unix time, missing without a valid time)
- `elapsedMs`, `stepMs` - Time in the current step and how long the step takes, in milliseconds; only while it runs
- `current` - Index in `lines` of the line under test, -1 before the first
- `responders` - The radio modules that answered its Signal Probe: `sn`, alarm line `line`, line setting `code`, signal `rssi` in dBm, the signal `gwRssi` in dBm at which the module heard the probe (missing if its answer did not tell), and whether it belongs to a smoke detector of the gateway (`known`)
- `lines` - The alarm lines to test, in this order:
    - `line`, `code` - Alarm line and the line setting the test is sent with; `registered` - an alarm line of the gateway
    - `step` - `waiting`, `running`, `done` (ran its full time; it replaced what earlier tests said), `stopped` (ended by the user), `failed` (see `reason`), `alarm` (stopped by an alarm), `skipped` (the discovery ended before)
    - `started`, `endSent` - The test was sent, and its end as well
    - `testLeftMs` - Only for a test that was sent and not ended: how long the smoke detectors may still be in it (they end it by themselves after about 15 minutes); -1 if not known
    - `modules` - Radio modules of the line heard during the test: the ones that asked who hears them, or whose question was answered, and those known to be of the line
    - `others` - Radio modules that only answered the questions of the line's modules: they belong to other installations
    - `links` - "One module hears another" entries heard during the test
    - `heard` - The radio modules heard during the test, the others included; once it is over

---
### `cc1101_status`
Set-up state of the radio

**Trigger:** Sent to a new subscriber right away, then on every change of the state (set-up, error, new pin configuration), when the gateway starts or ends a transmission, when the radio is [switched off or on](http-api.md#restcc1101radio) and once a minute while it is off

**Data Format:**
```json
{
  "event": "cc1101_status",
  "data": {
    "state": "ok",
    "mode": "rx",
    "configured": true,
    "offRemaining": 0
  }
}
```

**Fields:** as in [`GET /rest/cc1101/status`](http-api.md#restcc1101status)

---

### `cc1101-pins`
Pin configuration of the radio

**Trigger:** Sent to a new subscriber right away and whenever the configuration changes. For administrators only, like the HTTP endpoint: the subscription of another user is ignored. Up to v1.7.0 every signed-in user got this event

**Data Format:** the object of [`GET /rest/cc1101-pins`](http-api.md#restcc1101-pins)

Report only: a message with this event name sent by a client is ignored. The pins are changed with [`POST /rest/cc1101-pins`](http-api.md#restcc1101-pins) (administrators). Up to v1.6.1 any signed-in client could change them this way.

---

### `gateway-settings`
Gateway settings

**Trigger:** Sent to a new subscriber right away and whenever the settings change. For administrators only, like the HTTP endpoint: the subscription of another user is ignored. Up to v1.7.0 every signed-in user got this event

**Data Format:** the object of [`GET /rest/gateway-settings`](http-api.md#restgateway-settings)

Report only: a message with this event name sent by a client is ignored. The settings are changed with [`POST /rest/gateway-settings`](http-api.md#restgateway-settings) (administrators). Up to v1.6.1 any signed-in client could change them this way.

---

### `device-import`
What the gateway does after an import was committed

**Trigger:** `POST /rest/gateway-devices/import/commit` only hands the new device list over. Writing it to flash and updating Home Assistant happen afterwards in a task of their own, which reports its progress with this event

**Data Format:**
```json
{
  "event": "device-import",
  "data": {
    "state": "done",
    "ha": "renaming"
  }
}
```

**Fields:**

- `state` - Step that was completed:
    - `saved` - The device list is written to flash. `ha` is a boolean: whether the Home Assistant integration is enabled, i.e. whether an update of Home Assistant follows
    - `done` - The gateway is through. `ha` says what was done for Home Assistant:
        - `disabled` - The integration is not enabled
        - `offline` - No MQTT connection, nothing was sent. Everything is published on the next connect
        - `sent` - All changes were sent. Home Assistant does not acknowledge them
        - `renaming` - Sent, except for detectors whose entity IDs change: their rename cycle is still running and ends with a [`ha-entity-rename`](#ha-entity-rename) event that carries `background: true` (`sent`, `deferred` or `failed`). That event can also arrive before `done`

---

### `device-runtime`
Last seen / signal of supervised radio modules changed

**Trigger:** A packet that a radio module with radio link supervision (FM Pro X) originated or transmitted was received

**Data Format:**
```json
{
  "event": "device-runtime",
  "data": {
    "devices": [
      {
        "id": 1234567890,
        "lastSeen": "2026-11-23T17:14:12.000Z",
        "rssi": -87,
        "rssiTime": "2026-11-23T17:14:12.000Z"
      }
    ]
  }
}
```

**Fields:** only the detectors whose values changed, in the format of [`GET /rest/gateway-devices/runtime`](http-api.md#restgateway-devicesruntime). The values are not persisted on the gateway.

---

### `ha-entity-rename`
Progress of a Home Assistant entity-ID rename

**Trigger:** The entity IDs of one or more smoke detectors have to change while the option *Update entity IDs when a detector's location changes* is enabled - after a location was edited, after the option was switched on, after an import changed locations or brought detectors the gateway did not know, or when a rename that could not be sent earlier is caught up on an MQTT connect

**Data Format:**
```json
{
  "event": "ha-entity-rename",
  "data": {
    "state": "waiting",
    "count": 5,
    "detectors": ["Kitchen", "Hall", "Attic"]
  }
}
```

**Fields:**

- `state` - Step of the rename cycle:
    - `started` - A rename cycle begins
    - `removing` - The retained discovery configs are being cleared, so Home Assistant removes the entities
    - `waiting` - Pause that lets Home Assistant finish the removal
    - `publishing` - The discovery configs are being published again with the new entity IDs
    - `sent` - Everything was sent. Final state of a successful cycle; Home Assistant does not acknowledge the rename
    - `failed` - The MQTT connection was lost during the cycle. It is repeated on the next MQTT connect
    - `deferred` - There is no MQTT connection, nothing was sent. The rename is caught up on the next MQTT connect. Emitted on its own, without `started`
- `count` - Number of smoke detectors in the batch
- `detectors` - Locations of the first smoke detectors of the batch (at most 3); `count` covers the rest
- `background` - Only present (`true`) for a cycle caused by an import. The web interface shows no progress dialog for it: the import dialog reports it as its Home Assistant step (see [`device-import`](#device-import)); without that dialog only `deferred` and `failed` are reported

---

### Error Handling

**Connection Errors:**
- Without a valid token the connection gets no events
- A client that does not take an event within 1 second is disconnected and loses all its subscriptions

**Event Subscription Errors:**
- Unknown event names are silently ignored
- Messages that are not MessagePack maps in binary frames are silently ignored
- Subscribe only to the event names listed in the Framework Events and Genius Gateway Events sections

---

### Best Practices

1. **Selective Subscription** - Subscribe only to events you need to minimize bandwidth usage
2. **High-Frequency Events** - Be prepared to handle frequent updates from `rssi` (every second) and `analytics` (about every 2 s)
3. **Initial State** - Most events are only sent when something changes: read the current state over HTTP after connecting (e.g. [`/rest/gateway-devices`](http-api.md#device-management) for the alarm state)
4. **Reconnection Strategy** - Implement automatic reconnection with exponential backoff (start at 1s, max 30s)
5. **Resubscribe on Reconnect** - Store subscriptions and resubscribe after reconnection
6. **Message Buffering** - Consider buffering rapid events like `rssi` for display updates
7. **Resource Cleanup** - Unsubscribe from events before closing connection
8. **Error Recovery** - Handle MessagePack decode errors gracefully in case of malformed messages

---

### Connection Examples

#### JavaScript (Browser)
```javascript
import { encode, decode } from '@msgpack/msgpack';

const EVENTS = ['alarm', 'device-status', 'analytics'];

function connectEvents(token) {
  const ws = new WebSocket('ws://gateway.local/ws/events?access_token=' + encodeURIComponent(token));
  ws.binaryType = 'arraybuffer';

  ws.onopen = () => {
    EVENTS.forEach((name) => ws.send(encode({ event: 'subscribe', data: name })));
  };

  ws.onmessage = (message) => {
    const { event, data } = decode(message.data);
    switch (event) {
      case 'alarm':
        console.log('Alarm:', data.isAlarming);
        break;
      case 'device-status':
        console.log('Faulty:', data.numFaulty, 'battery low:', data.numBatteryLow);
        break;
      case 'analytics':
        console.log('Free heap:', data.free_heap);
        break;
    }
  };

  ws.onclose = () => setTimeout(() => connectEvents(token), 5000);
}

connectEvents('your_jwt_token');
```

#### Python
```python
import msgpack
import websocket  # websocket-client

TOKEN = 'your_jwt_token'
EVENTS = ['alarm', 'device-status', 'analytics']


def on_open(ws):
    for name in EVENTS:
        ws.send(msgpack.packb({'event': 'subscribe', 'data': name}), opcode=websocket.ABNF.OPCODE_BINARY)


def on_message(ws, message):
    msg = msgpack.unpackb(message)
    event, data = msg['event'], msg['data']
    if event == 'alarm':
        print('Alarm:', data['isAlarming'])
    elif event == 'device-status':
        print(f"Faulty: {data['numFaulty']}, battery low: {data['numBatteryLow']}")
    elif event == 'analytics':
        print('Free heap:', data['free_heap'])


ws = websocket.WebSocketApp(f'ws://gateway.local/ws/events?access_token={TOKEN}',
                            on_open=on_open, on_message=on_message)
ws.run_forever(reconnect=5)  # connects again after 5 s; on_open subscribes again
```

#### Node.js
```javascript
const WebSocket = require('ws');
const { encode, decode } = require('@msgpack/msgpack');

const EVENTS = ['alarm', 'device-status', 'analytics'];
let reconnectDelay = 1000;

function connect(token) {
  const ws = new WebSocket(`ws://gateway.local/ws/events?access_token=${token}`);

  ws.on('open', () => {
    reconnectDelay = 1000; // reset backoff
    EVENTS.forEach((name) => ws.send(encode({ event: 'subscribe', data: name })));
  });

  ws.on('message', (raw, isBinary) => {
    if (!isBinary) return;
    const { event, data } = decode(raw);
    console.log('Event:', event, 'Data:', data);
  });

  ws.on('close', () => {
    setTimeout(() => connect(token), reconnectDelay);
    reconnectDelay = Math.min(reconnectDelay * 2, 30000);
  });

  ws.on('error', (error) => console.error('WebSocket error:', error.message));
}

connect('your_jwt_token');
```

---

## `/ws/logger` - Packet Stream

### Connection Details

- **URL:** `/ws/logger`
- **Auth:** 🔒 User, or the logger token - see [below](#logger-token). Up to v1.7.0 the stream needed no token
- **Description:** Real-time binary stream of RF packets received by the CC1101 radio transceiver. Provides raw packet data for debugging, analysis, and visualization.

### Connection Flow

1. **Connect** - Establish the WebSocket connection with a token
2. **Receive ID** - Server sends unique client ID
3. **Stream** - Receive binary packet data continuously
4. **Disconnect** - Close connection when done

### Logger Token {#logger-token}

The packet stream is sent to clients that identify themselves, in one of two ways:

- **As a user** - with the JWT token of any signed-in user, administrator or not. This is what the built-in Packet Visualizer does. The connection is closed when the token ends, that is when the password of the user changes or the user is removed
- **With the logger token** - one token of the gateway for tools that have no login. An administrator generates it on the WebSocket Logger page or with [`POST /rest/wslogger/token`](http-api.md#restwsloggertoken). It gives access to the packet stream and to nothing else. A new token replaces the present one; replacing or revoking it disconnects the clients that came with it

Either token goes into the query parameter `access_token` or into the header `Authorization: Bearer <token>`.

### Message Format

#### Client ID (Server → Client, on connect)
```json
{
  "type": "id",
  "id": "wslogger:12345"
}
```

#### Packet Data (Server → Client, binary)

**Format:** Binary data structure (`cc1101_packet_t`)

**Structure:**
```c
struct cc1101_packet {
    uint64_t timestamp;           // Packet reception timestamp (µs since boot)
    uint8_t buffer[64];           // Raw CC1101 RX FIFO content
    uint8_t* data;                // Pointer to actual packet data
    size_t length;                // Packet data length (bytes)
}
```

**Buffer Contents:**

- First byte: Packet length
- Next N (Packt length) bytes: Packet data
- Last 2 bytes: Status (RSSI, LQI / CRC)

**Binary Stream Details:**

- **Type:** `HTTPD_WS_TYPE_BINARY`
- **Size:** 80 bytes per packet (fixed structure size)
- **Frequency:** Real-time as packets are received

For further details, also see [WebSocket Logging Interface](../features/websocket-interface.md).

### Usage Notes

- Only available when WebSocket logger is enabled (via `/rest/wslogger` or web frontend)
- A token is needed: the JWT token of a user or the [logger token](#logger-token)
- Multiple clients can connect simultaneously
- Each client receives all packets (broadcast)
- The gateway holds up to 16 HTTP and WebSocket connections at once; beyond that it closes the least recently used one, which can be an idle logger connection. A tool should connect again when its connection closes - the built-in Packet Visualizer does
- A client can name itself with the query parameter `client` (`/ws/logger?client=my-recorder`); the name is shown in the list of connected clients on the WebSocket Logger page and in [`/rest/wslogger/clients`](http-api.md#restwsloggerclients)
- Binary format requires client-side parsing
- Timestamp is in microseconds since device boot

---

### Error Handling

**Connection Errors:**
- Without a valid token the handshake is answered with `403 Forbidden` and no WebSocket is opened
- While the logger is disabled (via `/rest/wslogger` settings), a connection is refused in the same way
- Up to v1.7.0 the gateway answered the handshake before it checked: a refused connection opened and was closed again at once

**Stream Errors:**
- Connection drops if logger is disabled during active session
- Binary data parsing errors if client expects wrong packet format
- Verify logger is enabled before connecting: `GET /rest/wslogger`

---

### Best Practices

1. **Check Logger Status** - Verify logger is enabled via `/rest/wslogger` before connecting (needs a login; a tool with the logger token just connects)
2. **Binary Type Setting** - Always set `ws.binaryType = 'arraybuffer'` or `'blob'` for proper binary handling
3. **Efficient Parsing** - Use DataView for efficient binary data access
4. **High Data Rate** - Prepare for high packet rates during active RF communication
5. **Buffer Management** - Implement packet buffering if processing is slower than arrival rate
6. **Reconnection Strategy** - Implement exponential backoff reconnection (start at 1s, max 30s)
7. **Resource Management** - Close connection when not actively monitoring to reduce server load
8. **Timestamp Handling** - Timestamps are microseconds since boot, convert to absolute time if needed

---

### Connection Examples

#### JavaScript (Browser)
```javascript
// LOGGER_TOKEN: the logger token from the WebSocket Logger page
const loggerWs = new WebSocket('ws://gateway.local/ws/logger?client=browser-logger&access_token=' + LOGGER_TOKEN);
loggerWs.binaryType = 'arraybuffer';

loggerWs.onopen = () => {
  console.log('Connected to packet logger');
};

loggerWs.onmessage = (event) => {
  if (typeof event.data === 'string') {
    // Client ID message
    const msg = JSON.parse(event.data);
    console.log('Client ID:', msg.id);
  } else {
    // Binary packet data (cc1101_packet_t structure)
    const view = new DataView(event.data);
    
    // Parse structure fields
    const timestamp = view.getBigUint64(0, true); // Little endian
    
    // Buffer starts at offset 8, first byte is length
    const length = view.getUint8(8);
    
    // Extract packet data (starts at buffer[1])
    const packetData = new Uint8Array(event.data, 9, length);
    
    // Last 2 bytes of buffer are RSSI and LQI
    const rssi = view.getInt8(8 + length + 1);
    const lqi = view.getUint8(8 + length + 2);
    
    console.log('Packet:', {
      timestamp: timestamp,
      length: length,
      data: Array.from(packetData).map(b => b.toString(16).padStart(2, '0')).join(' '),
      rssi: rssi,
      lqi: lqi & 0x7F,
      crc_ok: (lqi & 0x80) !== 0
    });
  }
};

loggerWs.onerror = (error) => {
  console.error('WebSocket error:', error);
};

loggerWs.onclose = () => {
  console.log('Logger disconnected');
};
```

#### Python
```python
import websocket
import struct
import json

class PacketLoggerClient:
    def __init__(self, token, name='python-logger'):
        self.token = token  # the logger token from the WebSocket Logger page
        self.name = name  # shown on the WebSocket Logger page
        self.ws = None
    
    def on_open(self, ws):
        print('Connected to packet logger')
    
    def on_message(self, ws, message):
        if isinstance(message, str):
            # Client ID message
            msg = json.loads(message)
            print(f"Client ID: {msg['id']}")
        else:
            # Binary packet data
            # Parse cc1101_packet_t structure
            timestamp = struct.unpack('<Q', message[0:8])[0]  # uint64_t little endian
            
            # Buffer starts at offset 8
            length = message[8]  # First byte is length
            packet_data = message[9:9+length]
            
            # RSSI and LQI are last 2 bytes
            rssi = struct.unpack('b', bytes([message[8 + length + 1]]))[0]  # signed
            lqi_byte = message[8 + length + 2]
            lqi = lqi_byte & 0x7F
            crc_ok = (lqi_byte & 0x80) != 0
            
            print(f"Packet: timestamp={timestamp}µs, len={length}, "
                  f"data={packet_data.hex()}, rssi={rssi}dBm, "
                  f"lqi={lqi}, crc={crc_ok}")
    
    def on_error(self, ws, error):
        print(f'Error: {error}')
    
    def on_close(self, ws, close_status_code, close_msg):
        print('Logger disconnected')
    
    def connect(self):
        self.ws = websocket.WebSocketApp(
            f"ws://gateway.local/ws/logger?client={self.name}",
            header={"Authorization": "Bearer " + self.token},
            on_open=self.on_open,
            on_message=self.on_message,
            on_error=self.on_error,
            on_close=self.on_close
        )
        self.ws.run_forever()

# Usage
client = PacketLoggerClient(token='<logger token>', name='python-logger')
client.connect()
```

#### Node.js
```javascript
const WebSocket = require('ws');

class PacketLoggerClient {
  constructor(token, name) {
    this.token = token; // the logger token from the WebSocket Logger page
    this.name = name; // shown on the WebSocket Logger page
  }
  
  connect() {
    this.ws = new WebSocket(`ws://gateway.local/ws/logger?client=${this.name}`, {
      headers: { Authorization: `Bearer ${this.token}` }
    });
    this.ws.binaryType = 'arraybuffer';
    
    this.ws.on('open', () => {
      console.log('Connected to packet logger');
    });
    
    this.ws.on('message', (data) => {
      if (typeof data === 'string') {
        // Client ID message
        const msg = JSON.parse(data);
        console.log('Client ID:', msg.id);
      } else {
        // Binary packet data
        const buffer = Buffer.from(data);
        
        // Parse cc1101_packet_t structure
        const timestamp = buffer.readBigUInt64LE(0);
        const length = buffer.readUInt8(8);
        const packetData = buffer.slice(9, 9 + length);
        const rssi = buffer.readInt8(8 + length + 1);
        const lqiByte = buffer.readUInt8(8 + length + 2);
        const lqi = lqiByte & 0x7F;
        const crcOk = (lqiByte & 0x80) !== 0;
        
        console.log('Packet:', {
          timestamp: timestamp.toString(),
          length: length,
          data: packetData.toString('hex'),
          rssi: rssi,
          lqi: lqi,
          crc_ok: crcOk
        });
      }
    });
    
    this.ws.on('error', (error) => {
      console.error('WebSocket error:', error);
    });
    
    this.ws.on('close', () => {
      console.log('Logger disconnected');
    });
  }
}

const client = new PacketLoggerClient('<logger token>', 'node-logger');
client.connect();
```
