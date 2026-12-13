---
icon: tabler/topology-ring-2
---

# Alarm Lines Management

The Alarm Lines Management page provides a centralized interface for configuring and managing alarm lines in your Genius system. Alarm lines represent logical groupings of smoke detectors that communicate using the same radio ID, enabling coordinated alarm behavior across connected devices. This page allows you to add, edit, delete, and test alarm lines, as well as manage configurations via export/import functionality.

![Alarm Lines Management](../assets/images/software/gg-gateway-alarm-lines.png)

!!! info "Access Requirements"
    Alarm Lines Management is only accessible to users with administrator privileges.

## Understanding Alarm Lines

In Genius smoke detector systems, an **alarm line** is a communication channel identified by a unique numeric ID (`1` to `4294967294`). All smoke detectors configured for the same alarm line ID will:

- Receive and relay alarm signals from any detector on that line
- Trigger coordinated alarm responses (sirens activate simultaneously)
- Participate in line tests and system diagnostics

Each alarm line in your system must be registered in the gateway to enable proper monitoring and control.

Besides its ID, every alarm line has a **line setting**: the line its radio modules are set to with their rotary switches, for example `A.3` (Hekatron calls it the *Linie* of a module). An *FM Basis X* has no rotary switches and is fixed to `A.0`; an *FM Pro X* and the old *FM Basis* / *FM Pro* can be set to `A.0` - `G.9` and the collective alarm lines `H.0`, `H.1`, `H.2`, `H.4`, `H.5`, `H.7`. A radio module only reacts to packets of its alarm line ID **and** its line setting, so the gateway sends line test, fire alarm and commissioning for the line setting of the alarm line - see [Line Setting](#line-setting).

### MQTT Integration

When [Home Assistant Integration](../setup/connections.md#home-assistant-integration) is enabled, each alarm line is automatically published to MQTT with:

- **Button Controls**: Start/Stop line tests and fire alarms remotely via Home Assistant or any MQTT client
- **:material-state-machine: State Sensor**: Monitor current transmission status in real-time

The Home Assistant integration provides comparable functionality to the Web Interface for starting/stopping line tests or fire alarms, [as described below](#alarm-line-actions).

!!! abstract "Technical Details"
    See [MQTT API - Alarm Lines](../api/mqtt-topics.md#alarm-lines) for complete topic structure, payload formats, and integration examples.

## Alarm Lines List Overview

The alarm lines table displays all registered alarm lines with the following columns:

#### Name
A descriptive label for the alarm line (e.g., "First Floor", "Building A"), which helps identify the line in the interface and notifications. Below it, in grey, the unique numeric identifier of the alarm line (`#1` - `#4294967294`). This ID must match the configuration in your smoke detectors for proper communication.

#### Smoke Detectors
The locations of the smoke detectors whose alarm line is known to be this one - from an acoustic readout, a range test or the radio packets of their modules. Shown as soon as a detector with a radio module is registered.

While a smoke detector of the line is set to another line than the one the gateway sends for, every detector of the line shows its line as a small badge:

| Badge | Meaning |
|---|---|
| <span class="gg-badge gg-badge--warning gg-badge--xs">A.1</span> | The detector is set to another line than the one the gateway sends for - it would have to be set again |
| <span class="gg-badge gg-badge--outline gg-badge--xs">A.3</span> | The detector is set to the line the gateway sends for |

#### Line Setting {#line-setting-column}
The one line the gateway sends line test, fire alarm and commissioning for, see [Line Setting](#line-setting). The :tabler-info-circle: next to the column title explains it briefly; hover over a value for where it comes from.

The line setting is shown as a coloured badge as soon as it matters - when the line has radio modules with rotary switches, or when it is set to something other than A.0. The colour tells where it comes from:

| Display | Meaning |
|---|---|
| <span class="gg-line-muted">A.0</span> | Light grey, no badge: only *FM Basis X* modules on the line (fixed to A.0), or the line setting is not known and the gateway falls back to A.0 |
| <span class="gg-badge gg-badge--neutral">A.3</span> | Black: from the smoke detectors of the line |
| <span class="gg-badge gg-badge--primary">A.3</span> | Blue: set by hand in the [edit dialog](#editing-an-alarm-line) |
| <span class="gg-badge gg-badge--secondary">A.3</span> | Grey-blue: taken from a radio packet of the line |
| <span class="gg-badge gg-badge--warning">A.3</span><span class="gg-count">2</span> | Yellow with a number: smoke detectors of the line are set to another line - the number says how many. They carry a yellow badge with their line in the *Smoke Detectors* column and will not react to the gateway's packets. That happens when the detectors are set differently, or when a line setting set by hand or taken from a packet differs from theirs |

The colour names refer to the light theme of the web interface; its dark theme shows the same badges in its own shades.

Below the line setting a :tabler-link: tells where a **collective alarm** crosses to (see [collective alarm lines](../reverse-engineering/protocol-analysis.md#collective-alarm-lines)):

- A collective alarm line (`H.0`, `H.1`, `H.2`, `H.4`, `H.5`, `H.7`) shows the letters it is paired with - `A, B` for H.0, *all lines* for H.7. Hover over it for the alarm lines on the gateway that fall under them
- Another line shows the collective alarm lines on the gateway it is paired with, for example `H.0`
- A line whose setting is not known (A.0 assumed) shows nothing

![Alarm lines with a collective alarm line: H.0 names the letters it is paired with, the lines set to A.3 and B.1 name H.0](../assets/images/software/gg-gateway-alarm-lines-collective.png)

#### Source
How the alarm line was added. The column shows an icon; hover over it for the tooltip:

| Icon | Source | Tooltip | Added |
|---|---|---|---|
| :tabler-forms:{ .lg .middle } | **Manual** | "Manually added alarm line" | By an administrator with :tabler-circle-plus: **Add alarm line**, see [Manually Registering a New Alarm Line](#manually-registering-a-new-alarm-line) |
| :tabler-access-point:{ .lg .middle } | **Automatic** | "Alarm line extracted from Genius radio packet" | By the gateway, from a radio packet with an alarm line ID it did not know - a commissioning, alarm or line test packet, as enabled in [Gateway Settings](gateway-settings.md#alarm-lines). See [Automatic Alarm Line Discovery](#automatic-alarm-line-discovery) |
| :tabler-microphone:{ .lg .middle } | **Acoustic** | "Alarm line discovered via acoustic device readout" | When a smoke detector is saved whose [acoustic readout](device-management.md#adding-via-acoustic-readout) names an alarm line that is not registered yet, and **Add alarm line** is confirmed |
| :tabler-radar:{ .lg .middle } | **Signal probe** | "Alarm line discovered via signal probe" | With **Add alarm line** on the [Radio Survey](radio-survey.md#finding-smoke-detectors) page, for an alarm line of a radio module that is not registered yet |

The ID of an alarm line added automatically, acoustically or by a signal probe cannot be changed in the edit dialog - only its name and line setting.

#### Line Actions
Buttons to trigger RF actions for the line - start commissioning, line test, and fire alarm (described in detail below).

#### Manage
**Edit** and **delete** buttons for the alarm line entry itself.

## Initial Setup

When you first access the Alarm Lines Management page with no alarm lines configured, you'll see a helpful message:

> **No alarm lines registered yet.**
>
> Click the "+" button to manually add an alarm line or start the commissioning procedure of your smoke detectors.

You can proceed to [add a new alarm line](#adding-a-new-alarm-line) by either:

1. **Manual Registration**: Explicitly add alarm line IDs you've configured in your smoke detectors (recommended for planned installations)
2. **Automatic Discovery**: Enable automatic alarm line registration in [Gateway Settings](gateway-settings.md#add-alarm-line-from-line-test), then trigger any smoke detector-the gateway will automatically register the alarm line when it receives the packet

## Adding a New Alarm Line

### Manually Registering a New Alarm Line

!!! danger "For Advanced Users Only"
    Manual alarm line registration is only recommended for experienced and knowledgeable users and should only be performed for testing and development purposes. The alarm line ID must be known or determined beforehand.

    When using Genius Gateway to integrate an existing Genius smoke detector network into a home automation system, packet-based [automatic discovery of existing alarm lines](../setup/configure-gateway.md#adding-alarm-lines) should always be preferred.

To manually register a new alarm line:

1. Click the :tabler-circle-plus: **Add alarm line** button in the top-right corner
2. The "Add alarm line" dialog opens with empty fields

    ![Add Alarm Line](../assets/images/software/gg-gateway-alarm-lines-add.png)

3. Configure the alarm line as follows:

    ***ID***  
    Enter the alarm line ID (`1 - 4294967294`) that matches the configuration in your smoke detectors. This ID must be unique-the gateway will display an error if you attempt to register an ID that already exists.

    !!! warning "ID Validation"
        - The ID must be between `1` and `4294967294`
        - The ID must not already exist in your alarm lines list
        - The ID must match the alarm line configuration in your physical smoke detectors

    ***Name***  
    Enter a descriptive name (1-100 characters) to identify this alarm line. Use meaningful names like "First Floor", "East Wing", or "Building A - Zone 1" to help distinguish between multiple alarm lines.

    ***Line Setting***  
    Leave it on **Automatic** to take it from the smoke detectors of the line, or select the line the radio modules are set to with their rotary switches, see [Line Setting](#line-setting). For a line of *FM Basis X* modules Automatic is always right.

4. Click **Save** to register the alarm line

The new alarm line will immediately appear in the table and is ready to receive and process alarm packets.

### Automatic Alarm Line Discovery

When [automatic alarm line registration](gateway-settings.md#alarm-lines) is enabled in Gateway Settings, the gateway will automatically create new alarm line entries when it receives Genius packets with previously unknown alarm line IDs.

**Discovery Process:**

1. A smoke detector transmits a packet (alarm, line test, or status)
2. The gateway extracts the alarm line ID from the received packet
3. If the ID is not registered, the gateway automatically creates a new entry with:
    - **ID**: Extracted from the packet
    - **Name**: The ID followed by "(automatically added)", e.g. `2119672224 (automatically added)` - rename it as you like
    - **Source**: Marked as "Automatic" (:tabler-access-point:)
    - **Line setting**: Taken from the packet - the rotary position of the radio module that sent it. Packets of a Genius Gateway tell none; such a line starts on Automatic
4. A success notification appears: "New alarm line detected."

You can later edit automatically discovered alarm lines to assign meaningful names.

!!! tip "Discover during Commissioning"
    Enable [automatic registration during smoke detector commissioning](gateway-settings.md#add-alarm-line-from-commissioning) to quickly discover the alarm line that is currently set up in a commissioning process. After commissioning, assign meaningful names to each discovered line.

## Editing an Alarm Line

To modify an existing alarm line:

1. Click the :tabler-pencil: **Edit alarm line** button in the alarm line's row
2. The "Edit alarm line" dialog opens with current values

    ![Edit Alarm Line](../assets/images/software/gg-gateway-alarm-lines-edit.png)

3. Modify the **ID**, **Name** and/or **Line Setting** fields as needed

    !!! danger "Changing the ID"
        If you change an alarm line's ID, ensure your physical smoke detectors are reconfigured to match. Mismatched IDs will prevent proper alarm communication.
    
4. Click **Save** to apply changes

## Line Setting {#line-setting}

A radio module accepts a packet only if it carries both its alarm line ID and its line setting, and it forwards only packets of its own line setting. A packet sent for the wrong line setting is ignored by every module of the line - it does not even reach the ones in direct range (see [Line Addressing](../reverse-engineering/protocol-analysis.md#line-addressing-fm-basis-x-vs-old-fm-basis)). That is why the gateway sends its [line actions](#alarm-line-actions) for the line setting of the alarm line. Where it comes from:

| Line setting | Where it comes from | Shown as | Tooltip |
|---|---|---|---|
| **Automatic** (default) | The smoke detectors of the line: an *FM Basis X* is A.0, an *FM Pro X* tells it in an acoustic readout or in its radio packets, an old module in its radio packets or by the rotary position entered by hand. Detectors set differently: the most frequent line setting is used | <span class="gg-badge gg-badge--neutral">A.3</span>, or <span class="gg-line-muted">A.0</span> for a line of *FM Basis X* modules only | "From the smoke detectors of this line", or "FM Basis X - fixed to A.0" |
| **Automatic, not known** | No smoke detector of the line tells it, e.g. a line without registered detectors. The gateway sends for A.0 - and takes the line setting from the next radio packet of the line, which then counts as *taken from a radio packet* | <span class="gg-line-muted">A.0</span> | "Not known from the smoke detectors of this line - A.0 is used" |
| **Set by hand** | Selected in the [edit dialog](#editing-an-alarm-line) | <span class="gg-badge gg-badge--primary">A.3</span> | "Set by hand" |
| **Taken from a radio packet** | The packet that added the line [automatically](#automatic-alarm-line-discovery), or the first packet of a line whose detectors did not tell it | <span class="gg-badge gg-badge--secondary">A.3</span> | "Taken from a radio packet of this line" |

A line setting set by hand or taken from a packet stays until it is changed in the edit dialog - also when the detectors tell another one. Whenever smoke detectors of the line are set to another line than the one used, the value turns yellow, its tooltip says how many detectors differ, and the detectors carry a yellow badge with their line. Select **Automatic** to follow the detectors again.

![Line setting of a line whose detectors are set differently: yellow value with the number of differing detectors, badges at the detectors](../assets/images/software/gg-gateway-alarm-lines-line-setting.png)

Before a line action is sent to such a line, its confirmation dialog names the detectors that will not react:

![Confirmation of a line test with the warning about a detector set to another line](../assets/images/software/gg-gateway-alarm-lines-mismatch-warning.png){ .off-glb }

!!! info "Packets of a Genius Gateway"
    Packets sent by a Genius Gateway - this one or another one in range - are never used for the line setting. They carry the originator `FF FF FF FE`. Up to v1.5.0 Genius Gateway sent every packet for A.0, whatever the line was set to, and since v1.6.0 it sends for its own line setting, which can be the fallback A.0.

## Deleting an Alarm Line

To remove an alarm line from the system:

1. Click the :tabler-trash: **Delete alarm line** button in the alarm line's row
2. A confirmation dialog appears asking you to verify the deletion
3. Click **Yes** to permanently remove the alarm line

!!! warning "Consequences"
    Deleting an alarm line does not affect the physical smoke detector configuration - devices will continue operating on their configured alarm line ID.

!!! warning "While the MQTT connection is down"
    With the Home Assistant integration enabled, the gateway tells Home Assistant over MQTT that an alarm line is gone. If MQTT is switched on but the broker is not connected, it cannot, and the device of the line stays in Home Assistant until the gateway is connected again and removes it there (see [Removed Smoke Detectors and Alarm Lines](smart-home-integration.md#leftovers)) - or, if it was the last alarm line, until it is removed in Home Assistant by hand. The confirmation dialog then warns and names the line: **Abort** and delete it once MQTT is connected again, or go on. Loading alarm lines from a file warns the same way about the lines it removes.

## Import and Export

### Exporting Alarm Lines to File

To save your current alarm lines configuration:

1. Click the :tabler-device-floppy: **Save alarm lines to file** button in the top-right corner
2. Rename and save the file to the desired location

This file contains all alarm line configurations and can be used for backup or migration to another gateway.

### Importing Alarm Lines from File

!!! warning "Import Replaces All Alarm Lines"
    Importing alarm lines **replaces** the current configuration entirely. All existing alarm lines will be overwritten with the imported data. An alarm line that is not in the file is removed - and with it its device in Home Assistant.

To restore alarm lines from a previously exported file:

1. Click the :tabler-folder-open: **Load alarm lines from file** button in the top-right corner
2. Select a valid alarm lines file from your computer
3. If the gateway already has alarm lines, a dialog asks before anything is replaced. It tells how many alarm lines the file holds and lists the alarm lines of the gateway that would be **removed** (not in the file) or **renamed**. **Abort** leaves everything as it is

    ![Question before the alarm lines are replaced](../assets/images/software/gg-gateway-alarm-lines-replace.png){ .off-glb }

4. The gateway validates and imports the configuration
5. All existing alarm lines are replaced with the imported ones

## Alarm Line Actions

Each alarm line supports several commissioning, test and diagnostic actions. These actions transmit RF commands to all smoke detectors configured for that alarm line.

!!! info "Sent for the line setting"
    Every action is sent for the [line setting](#line-setting) of the alarm line, e.g. `A.3`. Radio modules set to another line ignore it. When smoke detectors of the line are set to another line, the confirmation of line test, fire alarm and commissioning names them and warns that they will not react.

!!! info "Action Behavior"
    - Only one action can be triggered at a time across all alarm lines
    - While the Genius Gateway is actively transmitting RF packets for the triggered action, a spinner icon is shown 

### :tabler-layout-grid-add: Start Commissioning

Starts the wireless commissioning (*Funk-Inbetriebnahme*) procedure for the selected alarm line. The gateway broadcasts the [Alarm Line Commissioning](../reverse-engineering/protocol-analysis.md#alarm-line-commissioning) packet (`0x03`) carrying the line's ID — over RF this does the same thing as mounting a smoke detector whose radio-module button has been held for several seconds.

Every smoke detector **already assigned to this alarm line** then enters commissioning mode for about **15 minutes**, signalling with a triple-tone and green blinking of the test button every 8 seconds. During this window you can add or re-enrol detectors following the procedure in the Hekatron *Funkmodul Basis X / Pro X* manual.

1. Click the :tabler-layout-grid-add: **Start commissioning** button
2. A confirmation dialog appears
3. Click **Yes** to proceed
4. The gateway transmits the commissioning packet [repetitively](../reverse-engineering/protocol-analysis.md#repetition) via RF
5. The button displays a spinner while RF transmission is in progress
6. Press the test button on every smoke detector that is signalling - both existing line members and any newly mounted ones - to confirm it and complete the commissioning sequence

### :tabler-location: Start Line Test

Initiates a line test on the selected alarm line. This command triggers all smoke detectors on the line to perform a coordinated test sequence, which the manufacturer states to last about 15 minutes unless it is stopped. After the start the radio modules of the line find out which of them hear each other; the gateway keeps what it hears of that and shows it on the [Radio Survey](radio-survey.md) page, whose [Find smoke detectors](radio-survey.md#finding-smoke-detectors) runs short line tests by itself.

!!! info "Line test, not network test"
    The radio protocol knows two tests that share one packet: the **line test** (about 15 minutes) and the **network test** (about 30 minutes). Up to v1.5.0 this action sent the value that starts a network test - a network test started by hand on a smoke detector sends the same value. Since v1.6.0 it starts a line test. See [Line Test / Network Test](../reverse-engineering/protocol-analysis.md#line-test-startstop).

1. Click the :tabler-location: **Start line test** button
2. A confirmation dialog appears
3. Click **Yes** to proceed
4. The gateway transmits the appropriate commands [repetitively](../reverse-engineering/protocol-analysis.md#repetition) via RF
5. The button displays a spinner while RF transmission is in progress

### :tabler-location-off: Stop Line Test

Stops an active line test on the selected alarm line. The same command also ends a network test started by a smoke detector.

1. Click the :tabler-location-off: **Stop line test** button
2. The gateway immediately transmits the appropriate commands [repetitively](../reverse-engineering/protocol-analysis.md#repetition) via RF
3. The button displays a spinner while RF transmission is in progress

### :tabler-flame-filled: Trigger Fire Alarm

Manually triggers a fire alarm on the selected alarm line. This activates all smoke detectors on the line as if smoke were detected.

!!! danger "Fire Alarm Warning"
    Triggering a fire alarm will activate sirens on all connected smoke detectors (i.e., all smoke detectors belonging to the corresponding alarm line).
    
    **Only use this feature for testing purposes in controlled conditions.**

!!! warning "Fire Alarm Detection"
    Self-triggered fire alarms are ignored by the gateway.

1. Click the :tabler-flame-filled: **Trigger fire alarm** button
2. A confirmation dialog appears
3. Click **Yes** to proceed
4. The gateway transmits the appropriate commands [repetitively](../reverse-engineering/protocol-analysis.md#repetition) via RF
5. The button displays a spinner while RF transmission is in progress

### :tabler-flame-off: Stop Fire Alarm

Stops an active fire alarm on the selected alarm line.

1. Click the :tabler-flame-off: **Stop fire alarm** button
2. The gateway immediately transmits the appropriate commands [repetitively](../reverse-engineering/protocol-analysis.md#repetition) via RF
3. The button displays a spinner while RF transmission is in progress

## Action Notifications

When an action is triggered, an initial notification confirms the action was sent. The gateway then monitors for completion and displays one of two notifications:

- **Success**: "The triggered action finished successfully." (action completed normally)
- **Timeout**: "The triggered action timed out." (no response received from Genius Gateway within timeout period)

## Related Documentation

- [Gateway Settings](gateway-settings.md) - Configure automatic alarm line registration and packet processing behavior
- [Overview](overview.md) - View real-time alarm status across all alarm lines and devices
- [Device Management](device-management.md) - Configure individual smoke detector devices

