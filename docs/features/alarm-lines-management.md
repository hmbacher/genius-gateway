---
icon: tabler/topology-ring-2
---

# Alarm Lines Management

The Alarm Lines Management page provides a centralized interface for configuring and managing alarm lines in your Genius system. Alarm lines represent logical groupings of smoke detectors that communicate using the same radio ID, enabling coordinated alarm behavior across connected devices. This page allows you to adopt, add, edit, delete, and test alarm lines, as well as manage configurations via export/import functionality.

![Alarm Lines Management](../assets/images/software/gg-gateway-alarm-lines.png)

!!! info "Access Requirements"
    Alarm Lines Management is only accessible to users with administrator privileges.

## Understanding Alarm Lines

In Genius smoke detector systems, an **alarm line** is a communication channel identified by a unique numeric ID (`1` to `4294967294`). All smoke detectors configured for the same alarm line ID will:

- Receive and relay alarm signals from any detector on that line
- Trigger coordinated alarm responses (sirens activate simultaneously)
- Participate in line tests and system diagnostics

The gateway tells two kinds of alarm lines apart:

- **Registered** alarm lines are the lines of the gateway - your own. Only for them the gateway sends line tests, fire alarms and commissioning, and only they are published to Home Assistant and MQTT.
- **Not registered** alarm lines are listed, nothing more: every line the gateway hears on the radio - also the one of a neighbour in range -, and lines that were added by hand or imported. See [Not Registered](#not-registered).

A line becomes a registered one by [adoption](#adopting-an-alarm-line): a line test or network test, started at one of its smoke detectors while the gateway waits for it, shows that the smoke detectors of the line are in your hands. Without that, anyone in radio range of your smoke detectors could start their sirens with a gateway of their own.

Besides its ID, every alarm line has a **line setting**: the line its radio modules are set to with their rotary switches, for example `A.3` (Hekatron calls it the *Linie* of a module). An *FM Basis X* has no rotary switches and is fixed to `A.0`; an *FM Pro X* and the old *FM Basis* / *FM Pro* can be set to `A.0` - `G.9` and the collective alarm lines `H.0`, `H.1`, `H.2`, `H.4`, `H.5`, `H.7`. A radio module only reacts to packets of its alarm line ID **and** its line setting, so the gateway sends line test, fire alarm and commissioning for the line setting of the alarm line - see [Line Setting](#line-setting).

### MQTT Integration

When [Home Assistant Integration](../setup/connections.md#home-assistant-integration) is enabled, each registered alarm line is automatically published to MQTT with:

- **Button Controls**: Start/Stop line tests and fire alarms remotely via Home Assistant or any MQTT client
- **:material-state-machine: State Sensor**: Monitor current transmission status in real-time

The Home Assistant integration provides comparable functionality to the Web Interface for starting/stopping line tests or fire alarms, [as described below](#alarm-line-actions).

!!! abstract "Technical Details"
    See [MQTT API - Alarm Lines](../api/mqtt-topics.md#alarm-lines) for complete topic structure, payload formats, and integration examples.

## Alarm Lines List Overview

The alarm lines table displays all registered alarm lines with the following columns:

#### Name
A descriptive label for the alarm line (e.g., "First Floor", "Building A"), which helps identify the line in the interface and notifications. The dot in front of it is the [colour](#colour) of the line on the Radio Survey page. Below the name, in grey, the unique numeric identifier of the alarm line (`#1` - `#4294967294`). This ID must match the configuration in your smoke detectors for proper communication.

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
| :tabler-forms:{ .lg .middle } | **Manual** | "Manually added alarm line" | By an administrator with :tabler-circle-plus: **Add alarm line**, see [Manually Adding an Alarm Line](#manually-adding-an-alarm-line) |
| :tabler-access-point:{ .lg .middle } | **Automatic** | "Alarm line extracted from Genius radio packet" | By the gateway, when it heard a radio packet with an alarm line ID it did not list |
| :tabler-microphone:{ .lg .middle } | **Acoustic** | "Alarm line discovered via acoustic device readout" | When a smoke detector is saved whose [acoustic readout](device-management.md#adding-via-acoustic-readout) names an alarm line that is not listed yet, and **Adopt alarm line** is chosen |
| :tabler-radar:{ .lg .middle } | **Signal probe** | "Alarm line discovered via signal probe" | With **Adopt** on the [Radio Survey](radio-survey.md#finding-smoke-detectors) page, for an alarm line of a radio module that is not listed yet |

The ID of a registered alarm line cannot be changed in the edit dialog - only its name, line setting and colour.

#### Line Actions
Buttons to trigger RF actions for the line - start commissioning, line test, and fire alarm (described in detail below).

#### Manage
**Edit** and **delete** buttons for the alarm line entry itself.

## Not Registered {#not-registered}

Below the alarm lines of the gateway the page lists the ones that are **not registered**, with their number:

![Alarm lines that are not registered, below the lines of the gateway](../assets/images/software/gg-gateway-alarm-lines-not-registered.png)

- **Heard on the radio**: every alarm line named in a radio packet the gateway receives - an alarm, a status change, a line test, a commissioning, the answer to a Signal Probe. Such a line is named `Line` and its ID, and carries the line setting of the packet. A notification tells when a line is heard for the first time: "An alarm line was heard. It is listed as not registered."
- **Added by hand or imported**, until it is adopted

A line that is not registered has a colour and a line setting, and the smoke detectors registered on it are named below its ID. The gateway sends nothing for it, and neither Home Assistant nor the [MQTT value tree](../api/mqtt-topics.md#mqtt-value-tree) gets it. Your smoke detectors on it are published as before - what is missing there is the line with its sums.

| Button | |
|---|---|
| :tabler-home-plus: **Adopt alarm line** | Makes the line one of the gateway, see [Adopting an Alarm Line](#adopting-an-alarm-line) |
| :tabler-eraser: **Forget alarm line** | Takes the line off the list, after a confirmation. A line that is heard again is listed again |

The list holds up to 100 alarm lines, registered or not.

!!! info "Lines from before v1.8.0"
    The alarm lines a gateway had when it was updated to v1.8.0 were taken over as registered. Look through them once: a line that is not yours - added from a packet of a neighbour's smoke detectors, for example - should be deleted.

## Initial Setup

When you first access the Alarm Lines Management page with no registered alarm lines, you'll see:

> **No alarm lines registered yet.**
>
> The alarm lines the gateway hears are listed here. Click the "+" button to add an alarm line by its ID.
>
> :tabler-radar: Find smoke detectors shows the smoke detectors in range and their alarm lines.

As soon as the gateway heard an alarm line, the text points to the list below: "Adopt one of the alarm lines below, or click the "+" button to add an alarm line by its ID."

**Find smoke detectors** in that text opens the [Radio Survey](radio-survey.md#finding-smoke-detectors) and starts its guided discovery. It shows which smoke detectors belong to which alarm line and how well the gateway hears them - a help to tell your own alarm line from those of the neighbourhood - and offers to adopt a line from its result.

## Adopting an Alarm Line {#adopting-an-alarm-line}

Adopting makes an alarm line a registered line of the gateway. It needs a smoke detector of the line in your hand - nothing else proves that the line is yours.

1. Click :tabler-home-plus: **Adopt alarm line** in the row of the line below *Not registered*
2. The dialog asks for a test and counts 5 minutes down

    ![The adoption waits for a test started at a smoke detector of the line](../assets/images/software/gg-gateway-alarm-lines-adopt.png){ .off-glb }

3. Start a **line test** or a **network test** at one of the smoke detectors of the line, as the manufacturer's operating instructions describe it - for a line test: twist a smoke detector out of its socket and press the red button of the radio module shortly (< 5 seconds)
4. The gateway hears the start of the test, adopts the line and tells so. A few seconds later it ends the test by itself

    ![The alarm line is adopted](../assets/images/software/gg-gateway-alarm-lines-adopted.png){ .off-glb }

5. Twist the smoke detector back into its socket and click **Close**

The line is now in the list of the gateway, with its line actions, and is announced to Home Assistant.

What counts and what does not:

- The start of the test has to come from a **smoke detector of this alarm line**. A line test another Genius Gateway sends is not taken, and neither is a test of another line
- The start has to be heard **while the dialog waits**. A test that ran before, an [acoustic readout](device-management.md#adding-via-acoustic-readout) or a stored file are no proof
- **Cancel** ends the adoption; so do the 5 minutes. The line stays not registered, and **Try again** starts over. The dialog closes by its buttons only - a click beside it does nothing, so that an adoption is not left waiting unseen
- One alarm line is adopted at a time, and not while a [discovery](radio-survey.md#finding-smoke-detectors) runs on the Radio Survey page. The radio has to be [switched on](../setup/system.md#radio-off)
- If the gateway did not hear the test, it is out of range of the smoke detector you used - try one nearer to the gateway

Adopting is also offered where the gateway comes across a line that is not registered: in the [list of alarm lines below the drawing](radio-survey.md#alarm-line-colours) and in the discovery result of the [Radio Survey](radio-survey.md) page, and after an [acoustic readout](device-management.md#adding-via-acoustic-readout) of a smoke detector on such a line.

## Adding a New Alarm Line

Usually nothing has to be added: the gateway lists an alarm line as soon as it hears a packet of it - [find the smoke detectors](radio-survey.md#finding-smoke-detectors) on the Radio Survey page, or press the test button of a smoke detector.

### Manually Adding an Alarm Line {#manually-adding-an-alarm-line}

An alarm line whose ID you know can be added before the gateway heard it:

1. Click the :tabler-circle-plus: **Add alarm line** button in the top-right corner
2. The "Add alarm line" dialog opens with empty fields

    ![Add Alarm Line](../assets/images/software/gg-gateway-alarm-lines-add.png)

3. Configure the alarm line as follows:

    ***ID***  
    Enter the alarm line ID (`1 - 4294967294`) of your smoke detectors. The gateway displays an error if the ID is listed already.

    ***Name***  
    Enter a descriptive name (1-100 characters) to identify this alarm line. Use meaningful names like "First Floor", "East Wing", or "Building A - Zone 1" to help distinguish between multiple alarm lines.

    ***Line Setting***  
    Leave it on **Automatic** to take it from the smoke detectors of the line, or select the line the radio modules are set to with their rotary switches, see [Line Setting](#line-setting). For a line of *FM Basis X* modules Automatic is always right.

4. Click **Save**

The line is listed as not registered, and the [adoption](#adopting-an-alarm-line) dialog opens right away. Cancel it to adopt the line later.

## Editing an Alarm Line

To modify an existing alarm line:

1. Click the :tabler-pencil: **Edit alarm line** button in the alarm line's row
2. The "Edit alarm line" dialog opens with current values

    ![Edit Alarm Line](../assets/images/software/gg-gateway-alarm-lines-edit.png)

3. Modify the **Name**, **Line Setting** and **Colour** as needed. The ID of a registered alarm line cannot be changed: another ID is another alarm line, which has to be adopted

4. Click **Save** to apply changes

### Colour {#colour}

Every alarm line has a colour. The [Radio Survey](radio-survey.md) page draws the smoke detectors of the line in it - the registered ones and the unknown ones alike -, which shows at a glance what belongs together.

The gateway proposes a colour when a line is listed: the next one of a table of 16 colours that no other line has yet. The edit dialog shows the table; a dot marks a colour another alarm line has, and the dialog names that line when you pick it. Pick one of them, or any other colour - with the :tabler-palette: button, which opens the colour dialog of the browser, or typed as `#rrggbb`.

A line has the same colour in the light and in the dark design of the web interface. The 16 colours of the table can be told from both grounds; for a colour of your own the dialog warns when it is hard to see in one of the designs. The red of a fault and the amber of a weak spot are best left to those.

## Line Setting {#line-setting}

A radio module accepts a packet only if it carries both its alarm line ID and its line setting, and it forwards only packets of its own line setting. A packet sent for the wrong line setting is ignored by every module of the line - it does not even reach the ones in direct range (see [Line Addressing](../reverse-engineering/protocol-analysis.md#line-addressing-fm-basis-x-vs-old-fm-basis)). That is why the gateway sends its [line actions](#alarm-line-actions) for the line setting of the alarm line. Where it comes from:

| Line setting | Where it comes from | Shown as | Tooltip |
|---|---|---|---|
| **Automatic** (default) | The smoke detectors of the line: an *FM Basis X* is A.0, an *FM Pro X* tells it in an acoustic readout or in its radio packets, an old module in its radio packets or by the rotary position entered by hand. Detectors set differently: the most frequent line setting is used | <span class="gg-badge gg-badge--neutral">A.3</span>, or <span class="gg-line-muted">A.0</span> for a line of *FM Basis X* modules only | "From the smoke detectors of this line", or "FM Basis X - fixed to A.0" |
| **Automatic, not known** | No smoke detector of the line tells it, e.g. a line without registered detectors. The gateway sends for A.0 - and takes the line setting from the next radio packet of the line, which then counts as *taken from a radio packet*. The test that proves an [adoption](#adopting-an-alarm-line) is such a packet | <span class="gg-line-muted">A.0</span> | "Not known from the smoke detectors of this line - A.0 is used" |
| **Set by hand** | Selected in the [edit dialog](#editing-an-alarm-line) | <span class="gg-badge gg-badge--primary">A.3</span> | "Set by hand" |
| **Taken from a radio packet** | The packet in which the line was [heard](#not-registered) for the first time, or the first packet of a line whose detectors did not tell it | <span class="gg-badge gg-badge--secondary">A.3</span> | "Taken from a radio packet of this line" |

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

This file contains the alarm lines of the gateway - the registered ones - with name, line setting and colour, and can be used for backup or migration to another gateway. Lines that are [not registered](#not-registered) are not written: they are no lines of the gateway.

### Importing Alarm Lines from File

!!! warning "Import Replaces All Alarm Lines"
    Importing alarm lines **replaces** the alarm lines of the gateway entirely. All registered alarm lines will be overwritten with the imported data. A registered alarm line that is not in the file is removed - and with it its device in Home Assistant. Lines that are [not registered](#not-registered) stay on their list.

To restore alarm lines from a previously exported file:

1. Click the :tabler-folder-open: **Load alarm lines from file** button in the top-right corner
2. Select a valid alarm lines file from your computer
3. If the gateway already has registered alarm lines, a dialog asks before anything is replaced. It tells how many alarm lines the file holds, lists the alarm lines of the gateway that would be **removed** (not in the file) or **renamed**, and names the lines of the file that will be **not registered**. **Abort** leaves everything as it is

    ![Question before the alarm lines are replaced](../assets/images/software/gg-gateway-alarm-lines-replace.png){ .off-glb }

4. The gateway validates and imports the configuration
5. The alarm lines of the gateway are replaced with the imported ones

!!! info "Registered is not in the file"
    Whether an alarm line is one of the gateway is kept in the gateway, not in the file - a file is easily changed. A line of the file that is registered on the gateway stays registered. Every other line of the file is listed as not registered and has to be [adopted](#adopting-an-alarm-line): after an import into another gateway, or after a factory reset, that is every line. The dialog names these lines before anything is replaced.

## Alarm Line Actions

Each registered alarm line supports several commissioning, test and diagnostic actions. These actions transmit RF commands to all smoke detectors configured for that alarm line. An alarm line that is [not registered](#not-registered) has none.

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

- [Gateway Settings](gateway-settings.md) - Configure packet processing behavior
- [Radio Survey](radio-survey.md) - The smoke detectors of every alarm line in range, in the colour of their line
- [Overview](overview.md) - View real-time alarm status across all alarm lines and devices
- [Device Management](device-management.md) - Configure individual smoke detector devices

