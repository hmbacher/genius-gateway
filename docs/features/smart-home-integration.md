---
icon: tabler/smart-home
---

# Smart Home Integration

Genius Gateway offers three ways of smart home integration via MQTT: simple alarm and fault notifications, a tree of plain values for any smart home system, and full Home Assistant device integration with comprehensive automation capabilities. They work independently of each other and can be switched on together.

| Approach | Description | Best for |
|----------|-------------|----------|
| [Simple Alarm Publishing](#simple-alarm-publishing) | Basic fire alarm notifications - and optionally battery warnings and faults - forwarded to your smart home system without individual device tracking. | Quick setup, simple alarm and fault notifications for all smart home systems with MQTT interface |
| [MQTT Value Tree](#mqtt-value-tree) | Every value of every smoke detector and alarm line on a topic of its own, as plain text - alarm, faults, location, alarm line and more. | openHAB, ioBroker, Node-RED, FHEM and other systems that bind MQTT topics directly to items or datapoints |
| [Home Assistant Integration](#home-assistant-integration) | Full device integration with automatic discovery, individual detector tracking, and rich automation possibilities. | Home Assistant users, detailed monitoring, advanced automation scenarios |

| Feature | Simple Alarm Publishing | MQTT Value Tree | Home Assistant Integration |
|---------|:-----------------------:|:---------------:|:--------------------------:|
| **Setup Complexity** | :material-star::material-star::material-star:<br>Minimal - one topic, a second one for faults | :material-star::material-star:<br>Low - switch it on, add detectors | :material-star:<br>Moderate - add detectors |
| **Detector Configuration** | :material-star::material-star::material-star:<br>Not required for alarms | :material-star:<br>Required | :material-star:<br>Required |
| **Fire Alarms** | **:material-check:**<br>One topic for all detectors, with the number alarming | **:material-check:**<br>Per detector, per alarm line and overall | **:material-check:**<br>Per detector |
| **Battery Warnings & Faults** | **:material-check:**<br>Optional fault topic: one summary of all registered detectors | **:material-check:**<br>Per detector, one topic per flag; counts per alarm line and overall | **:material-check:**<br>Per detector, live |
| **Unknown Detectors** | **:material-check:**<br>Alarms, if processing them is enabled | :material-close: | **:material-check:**<br>Supported |
| **Device Tracking** | :material-close: | **:material-check:**<br>Individual detectors | **:material-check:**<br>Individual Devices |
| **Location Information** | :material-close: | **:material-check:**<br>Topic per detector | **:material-check:**<br>Customizable |
| **Payload Format** | JSON | Plain text: `true` / `false`, a number or text | Home Assistant entities (MQTT Discovery) |
| **Automation Capabilities** | :material-star:<br>Basic - single trigger | :material-star::material-star:<br>Per detector and per alarm line | :material-star::material-star::material-star:<br>Advanced - per detector |
| **Platform Support** | :material-star::material-star::material-star:<br>Any MQTT platform | :material-star::material-star::material-star:<br>Any MQTT platform | :material-star::material-star:<br>Home Assistant optimized |
| **Historical Data**<br>(besides Genius Gateway) | :material-star:<br>Limited | :material-star::material-star:<br>Per value, kept by your system | :material-star::material-star::material-star:<br>Full Home Assistant history |
| **Alarm Lines** | :material-close: | **:material-check:**<br>Name, alarm and counts per line | **:material-check:**<br>Individual Devices |
| **Line Test Triggering** | :material-close: | :material-close: | **:material-check:**<br>Remote Control |
| **Fire Alarm Triggering** | :material-close: | :material-close: | **:material-check:**<br>Remote Control |
| **Gateway Monitoring** | Online / offline only<br>([status topic](../api/mqtt-topics.md#device-status-topic-lwt)) | Online / offline only<br>([status topic](../api/mqtt-topics.md#device-status-topic-lwt)) | **:material-check:**<br>Device Status & Diagnostics |
| **Remote Gateway Control** | :material-close: | :material-close: | **:material-check:**<br>Restart & Settings |

## Simple Alarm Publishing

### Overview

Simple alarm publishing provides a straightforward way to integrate fire alarm detection into your smart home system. When any smoke detector in range triggers an alarm, Genius Gateway publishes a message to a central MQTT topic. Optionally, battery warnings and faults of the registered smoke detectors go to a second topic.

**Key Characteristics:**

- **Single topic** for all alarm events
- **Optional fault topic** with a status summary - low battery, device faults, radio link faults, dismounting - see [Battery Warnings and Faults](#battery-warnings-and-faults)
- **No device configuration** required in Genius Gateway for alarms
- **Detects unknown detectors** within radio range (if enabled)
- **System agnostic** - compatible with any MQTT-capable smart home platform

### How It Works

1. **Detection**: Genius Gateway continuously monitors 868 MHz radio traffic for Genius Plus X alarm signals
2. **Processing**: When an alarm packet is detected, the gateway processes the alarm state
3. **Publishing**: Alarm information is published to the configured MQTT topic
4. **Counter**: The message includes how many detectors are currently in alarm state

See the [MQTT API - Global Alarm State Topic](../api/mqtt-topics.md#global-alarm-state-topic) for detailed payload format and examples.

### Battery Warnings and Faults

Smoke detectors also announce a **low battery**, **device faults**, **radio link faults** and **dismounting** over the air. With **simple fault publishing** enabled, the gateway publishes a status summary to a second topic whenever one of these changes: how many detectors are faulty or low on battery, and which ones with which flags.

Unlike alarms, these are only tracked for smoke detectors **registered** in Genius Gateway - the status is kept per detector (see [Current Status](device-management.md#current-status)).

See the [MQTT API - Global Fault State Topic](../api/mqtt-topics.md#global-fault-state-topic) for the payload format.

### Configuration Requirements

To enable simple alarm publishing:

1. **[Configure MQTT broker connection](../setup/connections.md#mqtt)** - Set up connection to your MQTT broker
2. **[Enable Simple Alarm Publishing](../setup/connections.md#simple-alarm-publishing)** - Configure the alarm topic and enable publishing; optionally enable fault publishing as well
3. **[(Optional) Enable unknown detector processing](gateway-settings.md#process-alerts-from-unknown-smoke-detectors)** - Allow detection of detectors not explicitly configured

!!! gg "Works with Known and Unknown Detectors"
    Simple Alarm Publishing works with or without smoke detectors configured in Genius Gateway. However, if no smoke detectors are configured, [processing alarms from unknown smoke detectors](gateway-settings.md#process-alerts-from-unknown-smoke-detectors) **must** be enabled for Genius Gateway to detect and forward fire alarms.

## MQTT Value Tree {#mqtt-value-tree}

### Overview

For smart home systems other than Home Assistant - openHAB, ioBroker, Node-RED, FHEM or a shell script - the MQTT value tree publishes every value of every registered smoke detector and alarm line to a topic of its own, as plain text: `true` / `false`, a number or text. There is no JSON to parse - a topic can be bound directly to an item, a datapoint or a flow.

**Key Characteristics:**

- **One topic per value** below a root topic, by default `genius-gateway/<mac>`
- **Plain text payloads**, retained on the broker
- **Per smoke detector**: alarm, location, serial numbers, alarm line, battery low, device fault, radio link fault, dismounted, reported missing - and for *FM Pro X* modules last seen and signal strength
- **Per alarm line**: name, alarm, the number of alarming and faulty detectors, the number of detectors
- **Overall**: alarm, the number of alarming and faulty detectors
- **Publishes only** - line test and fire alarm are triggered via [Home Assistant](#alarm-lines) or the [REST API](../api/http-api.md)

Example, with the default root:

```
genius-gateway/1a2b3c4d5e6f/alarm                              false
genius-gateway/1a2b3c4d5e6f/devices/3/location                 Hallway
genius-gateway/1a2b3c4d5e6f/devices/3/battery_low              false
genius-gateway/1a2b3c4d5e6f/devices/3/line_id                  2119672224
genius-gateway/1a2b3c4d5e6f/lines/2119672224/fault_count       0
```

### How It Works

1. **Detection**: Genius Gateway keeps the current values of all registered smoke detectors and alarm lines up to date from the radio packets it receives
2. **Publishing**: Only changes are published - alarms and faults within about a second
3. **Unknown values**: A value nobody reported has no payload - battery low, faults and dismounting stay empty until the smoke detector announced them or an acoustic readout delivered them
4. **Reconnect**: After every (re)connect the whole tree is published again, and topics of deleted smoke detectors are cleared

!!! note "Registered smoke detectors only"
    Unlike the alarm topic of Simple Alarm Publishing, the value tree only covers smoke detectors registered in Genius Gateway - alarms of unknown smoke detectors do not appear in it.

See the [MQTT API - MQTT Value Tree](../api/mqtt-topics.md#mqtt-value-tree) for all topics and the publishing behaviour.

### Configuration Requirements

To enable the MQTT value tree:

1. **[Configure MQTT broker connection](../setup/connections.md#mqtt)** - Set up connection to your MQTT broker
2. **[Enable the MQTT Value Tree](../setup/connections.md#mqtt-value-tree)** - Optionally set a root topic of your own
3. **[Add devices to Genius Gateway](../setup/configure-gateway.md)** - Register smoke detectors and/or alarm lines

!!! tip "Is the gateway still there?"
    The values stay on the broker when the gateway goes offline. Watch the [device status topic](../api/mqtt-topics.md#device-status-topic-lwt) (`online` / `offline`) to notice an outage - with the default root it sits right next to the tree (`genius-gateway/<mac>/status`).

## Home Assistant Integration

### Key Benefits

- Automatic Setup
- Rich Entity Information
- Advanced Automations
- Configuration Synchronization

### Home Assistant's MQTT Discovery

The Home Assistant integration leverages [MQTT Discovery :material-open-in-new:](https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery) to automatically register Genius Gateway components as individual devices and entities in Home Assistant. This integration supports three types of devices:

- **[Gateway Device](#gateway-device)** - Gateway monitoring and remote control with diagnostic sensors, buttons, and switches
- **[Smoke Detectors](#smoke-detectors)** - Individual smoke detector monitoring with binary sensors
- **[Alarm Lines](#alarm-lines)** - Remote control and status monitoring with buttons and sensors

Home Assistant's MQTT Discovery allows devices to automatically register themselves by publishing configuration messages to specific topics. When Genius Gateway publishes discovery messages, Home Assistant automatically creates entities without any manual configuration.

### Multiple Gateways on One Broker

Several Genius Gateways can share one MQTT broker and one Home Assistant. Each gateway is a device of its own there, and each publishes its states below its own topics.

A smoke detector or an alarm line that two gateways have registered - both in range of the same alarm line, or a second gateway for tests - is a device below each of them, and each shows what its gateway receives. Up to v1.7.0 it was one device, and Home Assistant followed the gateway that announced it last; the update to v1.8.0 [re-creates the smoke detectors and alarm lines](../setup/connections.md#several-gateways) in Home Assistant.

!!! warning "Upgrading from firmware v1.5.0 or earlier"
    The topic layout changed in v1.6.0: base topics lost a redundant namespace level and no longer derive from the (user-editable) Device Name, so they no longer embed the gateway's MAC address twice.

    The gateway clears its own old retained messages on the first MQTT connect after the upgrade, so no manual broker cleanup is normally needed. See [Home Assistant Integration](../setup/connections.md#home-assistant-integration) for the details and the two things worth verifying afterwards.

### Removed Smoke Detectors and Alarm Lines {#leftovers}

When a smoke detector or an alarm line is removed from the gateway, the gateway clears its discovery messages and states on the broker, and Home Assistant removes the device. If the broker is not connected at that moment, the messages stay - they are retained - and Home Assistant keeps showing the device.

The gateway makes up for it. After every MQTT connect and every change of the Home Assistant settings it looks at what the broker retains below its own base topic. A smoke detector or an alarm line that has topics there but is not known to the gateway is a leftover: the gateway clears its states and its discovery messages, and the device disappears from Home Assistant. This takes about ten seconds after the connect.

The gateway is careful with what it clears:

- **Its own topics only** - a discovery message is cleared only if it points to the base topic of this gateway. Another gateway on the same broker that knows the same smoke detector keeps its entities.
- **Not with an empty list** - while the gateway has no smoke detector at all, it clears no smoke detector, and likewise for alarm lines: an emptied list cannot be told from a lost one. After **Delete all** with the broker not connected, remove the devices in Home Assistant by hand - or they go once the gateway has a smoke detector again.
- **Not while a smoke detector is unreadable** - if the gateway could not read the file of a detector at its start, that detector is missing, not removed. Nothing is cleared until the notice about it has been acknowledged.

### Configuration Requirements

To enable Home Assistant MQTT Discovery integration in Genius Gateway:

1. **[Configure MQTT broker connection](../setup/connections.md#mqtt)** - Set up connection (must be same broker as Home Assistant)
2. **[Enable Home Assistant Integration](../setup/connections.md#home-assistant-integration)** - Enable MQTT Discovery; optionally adjust the discovery prefix and device identity (device name, manufacturer, model)
3. **[Add devices to Genius Gateway](../setup/configure-gateway.md)** - Register smoke detectors and/or alarm lines

Ensure MQTT Discovery is enabled in your Home Assistant configuration:

```yaml
# configuration.yaml
mqtt:
  broker: YOUR_BROKER_IP
  discovery: true  # This is usually enabled by default
  discovery_prefix: homeassistant  # Must match Genius Gateway prefix
```

## Gateway Device

### Overview

The Genius Gateway itself is automatically published to Home Assistant as a device when Home Assistant Integration is enabled. This provides comprehensive monitoring and remote control capabilities for the gateway itself.

The gateway device registers with:

- **Device Information** - Manufacturer, model, firmware version, and web interface link
- **1 Status Sensor** - Online/Offline state
- **3 Diagnostic Sensors** - System health (free heap memory, core temperature) and the reason of the last reset
- **1 Restart Button** - Remote restart capability
- **4 Configuration Switches** - Remote settings control
- **1 Update Entity** - Firmware update management with automatic version checking

This integration enables proactive monitoring, remote maintenance, and dynamic configuration without requiring physical access to the gateway.

!!! info "Entities are unavailable while the gateway is offline"
    When the gateway loses its connection to the MQTT broker - no WiFi, no power, a restart - every entity of the gateway, the smoke detectors and the alarm lines turns *unavailable* in Home Assistant, and the **Status** sensor shows `offline`. Home Assistant therefore never shows a smoke detector as fine while nobody is listening.

    A restart is noticed at once. If the gateway just disappears, the broker notices it after one and a half times the MQTT keep alive - about three minutes with the default of 120 seconds. An automation on the **Status** sensor is an easy way to get notified.

### Entities Overview

| Entity Type | Name | Purpose | Update Interval | Category |
|-------------|------|---------|-----------------|----------|
| **Sensor** | Status | Connection state of the gateway: `online` / `offline` | On connect and disconnect | diagnostic |
| **Sensor** | Free Heap | Memory usage monitoring (percentage) | Every 60 seconds | diagnostic |
| **Sensor** | Core Temperature | Internal temperature monitoring (°C) | Every 60 seconds | diagnostic |
| **Sensor** | Last Reset Reason | Why the gateway last restarted (power-on, software restart, watchdog, brownout, ...) | Every 60 seconds | diagnostic |
| **Sensor** | Radio | Whether the gateway listens: `listening`, `off` ([switched off](../setup/system.md#radio-off) for a limited time) or `not ready` (not set up) | On change | diagnostic |
| **Button** | Restart | Trigger gateway restart remotely | On demand | - |
| **Switch** | Alert on Unknown Detectors | Enable/disable processing of unknown detectors | On change | config |
| **Switch** | Add Line from Commissioning | Auto-add lines from commissioning packets | On change | config |
| **Switch** | Add Line from Alarm | Auto-add lines from alarm packets | On change | config |
| **Switch** | Add Line from Line Test | Auto-add lines from line test packets | On change | config |
| **Update** | Firmware Update | Automatic version checking and OTA updates | Every 6 hours | - |

### Monitoring Capabilities

#### System Health Monitoring

**Free Heap Memory**
  
- Displays available heap memory as percentage of total heap
- Updated every 60 seconds
- Useful for detecting memory leaks or resource exhaustion
- Can trigger alerts when memory drops below threshold

**Core Temperature**

- Monitors ESP32 internal temperature sensor
- Updated every 60 seconds
- Helps identify thermal issues or inadequate cooling
- Can trigger alerts when temperature exceeds safe operating range

#### Device Status

The gateway automatically reports its online/offline status to Home Assistant:

- **Online** - Gateway connected to MQTT broker and operating normally
- **Offline** - Gateway disconnected (shown via MQTT Last Will and Testament)

### Remote Control Capabilities

#### Restart Button

Remote restart functionality eliminates the need for physical access to the gateway:

- **Use Case:** Apply configuration changes that require restart
- **Use Case:** Recover from transient issues without site visit
- **Use Case:** Scheduled maintenance/restart via automation

#### Configuration Switches

Four switches provide remote control of key gateway settings. For detailed explanations of each setting, see [Gateway Settings](gateway-settings.md):

- **[Alert on Unknown Detectors](gateway-settings.md#process-alerts-from-unknown-smoke-detectors)** - Control processing of alerts from unregistered smoke detectors
- **[Add Line from Commissioning](gateway-settings.md#add-alarm-line-from-commissioning)** - Auto-discover alarm lines during detector commissioning
- **[Add Line from Alarm](gateway-settings.md#add-alarm-line-from-alarm)** - Auto-discover alarm lines during alarm events
- **[Add Line from Line Test](gateway-settings.md#add-alarm-line-from-line-test)** - Auto-discover alarm lines during line tests

!!! info "Bidirectional Synchronization"
    All switch states are synchronized bidirectionally between Home Assistant and the gateway web interface. Changes made in either location are immediately reflected in the other.

#### Firmware Updates

The gateway includes automatic firmware update capability with Home Assistant integration:

- **Automatic Version Checking** - Gateway checks for new releases. Until the first check after a start has succeeded, the entity is *unknown* - it does not read "up to date" before GitHub was asked
- **Update Notification** - Home Assistant shows "Update Available" badge when new version is released. A release without a firmware file for the board of the gateway is not offered - there is nothing to install
- **Release Notes** - Direct link to GitHub releases for changelog details
- **Breaking Changes** - Home Assistant installs without a further question. If the update brings [breaking changes](../setup/system.md#breaking-changes) - in the latest release or in one it skips - the release summary of the entity names the versions: read their release notes first
- **One-Click Installation** - Install updates directly from Home Assistant. The gateway only acts on the install command Home Assistant sends (`INSTALL`); any other message on the install topic and a retained one are ignored
- **Progress Tracking** - Monitor installation progress via Home Assistant
- **Automatic Restart** - Gateway restarts automatically after successful installation

!!! warning "Requirements"
    Firmware updates require an active internet connection. The gateway must be able to reach `github.com` and `objects.githubusercontent.com`.

![Genius Gateway Update Entity](../assets/images/doc/ha/ha-genius-gateway-device-firmware-notify.png){ width="50%" }  
*The Genius Gateway's Update Entity signalizing an available firmware update*

![Genius Gateway Firmware Upgrade in progress](../assets/images/doc/ha/ha-genius-gateway-device-firmware-running.png){ width="60%" }  
*The Home Assistant's built-in update capability, including version numbers, release names and live update progress*

### Home Assistant Visual Integration

The gateway device appears alongside smoke detectors and alarm lines in Home Assistant's device registry.

![Genius Gateway Device](../assets/images/doc/ha/ha-genius-gateway-device.png)
*The central Genius Gateway device with configuration options and system values, along with linked smoke detectors and alarm lines*

### Automation Examples

#### Low Memory Alert

Monitor heap memory and send notification when critically low:

```yaml
automation:
  - alias: "Gateway Low Memory Warning"
    trigger:
      - platform: numeric_state
        entity_id: sensor.genius_gateway_free_heap
        below: 30
    action:
      - service: notify.mobile_app
        data:
          title: "Gateway Memory Low"
          message: "Genius Gateway free heap: {{ states('sensor.genius_gateway_free_heap') }}%"
```

#### High Temperature Alert

Monitor core temperature and trigger alert if overheating:

```yaml
automation:
  - alias: "Gateway High Temperature Warning"
    trigger:
      - platform: numeric_state
        entity_id: sensor.genius_gateway_core_temperature
        above: 60
    action:
      - service: notify.mobile_app
        data:
          title: "Gateway Overheating"
          message: "Genius Gateway temperature: {{ states('sensor.genius_gateway_core_temperature') }}°C"
```

!!! abstract "Technical Details"
    See [MQTT API - Gateway Device](../api/mqtt-topics.md#gateway-device) for complete topic structure, payload formats, and detailed configuration examples.

## Smoke Detectors

### Overview

Each smoke detector registered in Genius Gateway is automatically published to Home Assistant as an individual sub-device. This provides rich functionality including:

- **Automatic device discovery** - No manual configuration in Home Assistant
- **Individual detector tracking** - Monitor each detector's state separately
- **Rich device information** - Model, manufacturer, serial number, location
- **Live status** - Battery low, device fault, radio link fault and dismounting as reported by the detector over the air
- **Diagnostic entities** - Detailed readout data after acoustic service
- **Automation capabilities** - Create detector-specific automations
- **Historical data** - Track alarm history per detector

### Entities Overview

| Entity | Category | Available | Description |
|--------|----------|-----------|-------------|
| **Smoke Detector** (binary_sensor) | Control | Always | Alarm state `ON`/`OFF` |
| **Battery** (binary_sensor) | Diagnostic | Once known | Battery low |
| **Smoke Detector State** (binary_sensor) | Diagnostic | Once known | Internal device fault |
| **Radio Module State** (binary_sensor) | Diagnostic | Once known | Radio link fault, or radio module [reported missing](device-management.md#radio-link-supervision) |
| **Dismount** (binary_sensor) | Diagnostic | Once known | Detector dismounted from its base (`tamper`) - detected by old FM Pro modules only, see [Current Status](device-management.md#current-status) |
| **Deinstallation Count** | Diagnostic | After readout | Lifetime deinstall count |
| **Last Service** | Diagnostic | After readout | Timestamp of last acoustic readout |
| **Radio Module Model** | Diagnostic | After readout | Model name (e.g. FM Basis X) |
| **Alarm Line ID** | Diagnostic | When known - from a readout or the radio packets of the module | FM line identifier |
| **Alarm Line** | Diagnostic | When known - from a readout or the radio packets of the module | Line character + number (e.g. A.0) |
| **Production Date** | Diagnostic | After readout | Smoke detector manufacturing date |
| **Radio Module Serial** | Diagnostic | After readout | Radio module serial number |
| **Alarms (Total)** | Diagnostic | After readout | Lifetime alarm count |
| **Alarms (3 Months)** | Diagnostic | After readout | Alarm count in last 3 months |
| **Radio Interference** | Diagnostic | After readout | Radio interference level (%) |
| **Last Seen** | Diagnostic | FM Pro X only, once heard | When a packet of the radio module was last received - see [Radio link supervision](device-management.md#radio-link-supervision) |
| **Signal Strength** | Diagnostic | FM Pro X only, once heard | Signal strength (dBm) of the last packet the radio module transmitted itself |

The four status entities (Battery, Smoke Detector State, Radio Module State, Dismount) show the detector's [current status](device-management.md#current-status) and update **live** when the detector reports a change over the air. Each one shows as **unavailable** until its state is known - from a status the detector reported, an acoustic readout (except Dismount) or a manual reset. Smoke detectors report a flag only when it changes, so an "OK" before that would be a guess.

All other diagnostic entities show as **unavailable** until the first acoustic readout is performed via the SmartSonic interface.

!!! info "Shared MQTT State Topic"
    All 14 diagnostic entities share a single MQTT state topic (`diagnostics/state`) that carries a JSON payload with all values. Availability is folded into the same payload - there is no separate availability topic. This reduces MQTT traffic and keeps the broker's retained-message store lean. See [MQTT API - Diagnostic Entities](../api/mqtt-topics.md#diagnostic-entities-status-and-readout) for the full payload schema.

### Home Assistant Visual Integration

**Overview Dashboard**

![Multiple smoke detectors displayed in Home Assistant's overview dashboard showing their online status and locations](../assets/images/doc/ha/ha-overview.png)
*Genius Plus X smoke detectors on a Home Assistant dashboard, one card per area*

**Detector Detail View**

![Smoke sensor of a single smoke detector with its state history and activity](../assets/images/doc/ha/ha-detector-smoke-sensor.png)
*Smoke sensor of a single detector: current state (here Clear, no smoke), history and activity; the device page behind it shows manufacturer, model and serial number*

**Device Information**

![Smoke detector device page with its sensors, status and diagnostic entities](../assets/images/doc/ha/ha-detector-device.png)
*Complete device information with manufacturer details, model identification, assigned area, status and diagnostic entities*

### Automation Example

#### Low Battery Notification

Notify as soon as a smoke detector reports a low battery over the air. The trigger uses the `battery` device class state `on` (shown as *Low*); the transition from *unavailable* to *Normal* after a gateway restart or the first readout does not fire it.

```yaml
automation:
  - alias: "Smoke Detector Battery Low"
    trigger:
      - platform: state
        entity_id: # the "Battery" entities of your smoke detectors
          - binary_sensor.genius_plus_x_battery
          - binary_sensor.genius_plus_x_battery_2
        to: "on"
    action:
      - service: notify.mobile_app
        data:
          title: "Smoke detector battery low"
          message: "{{ trigger.to_state.attributes.friendly_name }} reports a low battery."
```

Faults work the same way with the *Smoke Detector State*, *Radio Module State* (`problem`) and *Dismount* (`tamper`) entities.

!!! abstract "Technical Details"
    See [MQTT API - Smoke Detectors](../api/mqtt-topics.md#smoke-detectors) for complete topic structure, payload formats, and configuration examples.

## Alarm Lines

### Overview

Each alarm line registered in Genius Gateway is automatically published to Home Assistant as an individual device with multiple entities for remote control and monitoring.

When Home Assistant Integration is enabled, each alarm line appears in Home Assistant with:

- **5 Button Entities** - Start commissioning, Start/Stop line test, Start/Stop fire alarm
- **1 Sensor Entity** - Real-time transmission state monitoring

The Button Entities provides comparable functionality to the Web Interface for starting/stopping line tests or fire alarms, as described in [Alarm Lines Management](alarm-lines-management.md#alarm-line-actions).

### Home Assistant Visual Integration

**Alarm Line Device with Entities**

![Alarm line device showing button controls and transmission state sensor](../assets/images/doc/ha/ha-alarmlines-device.png)
*Alarm line device with button controls for commissioning, line test and fire alarm operations, plus transmission state sensor*

**Transmission State Sensor**

![Transmission state sensor showing current operation status](../assets/images/doc/ha/ha-alarmlines-running-transmission.png){ width="33%"}  
*Real-time transmission state sensor tracking current alarm line operations*

!!! abstract "Technical Details"
    See [MQTT API - Alarm Lines](../api/mqtt-topics.md#alarm-lines) for complete topic structure, payload formats, button configurations, and sensor states. Also see [Alarm Lines Management - MQTT Integration](alarm-lines-management.md#mqtt-integration) for operational details.

## Related Documentation

- **[Configure Gateway](../setup/configure-gateway.md)** - Step-by-step setup guide for both integration types
- **[Connections - MQTT](../setup/connections.md#mqtt)** - Detailed MQTT configuration including broker setup and authentication
- **[Connections - MQTT Value Tree](../setup/connections.md#mqtt-value-tree)** - Switch on the value tree and set its root topic
- **[Gateway Settings](gateway-settings.md)** - Enable unknown detector processing and automatic alarm line discovery
- **[Device Management](device-management.md)** - Adding and managing smoke detectors in Genius Gateway
- **[Alarm Lines Management](alarm-lines-management.md)** - Configure alarm lines and understand MQTT integration capabilities
- **[MQTT API](../api/mqtt-topics.md)** - Complete MQTT topic structure and payload documentation
