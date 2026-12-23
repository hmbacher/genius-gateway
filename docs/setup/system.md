---
icon: tabler/adjustments
---

# System

The System pages provide comprehensive information about the Genius Gateway's hardware status, performance metrics, diagnostic tools, and firmware management capabilities.

## :tabler-stethoscope: System Status

The System Status page displays detailed information about the gateway's current operating state, hardware configuration, and resource utilization. This information updates in real-time via WebSocket connection.

![System Status](../assets/images/software/gg-system-status.png)

### System Information

The status page displays a lot of self-explaning system related information.

### Device Management Actions

At the bottom of the System Status page, several management actions are available:

#### :tabler-reload: Restart

Performs a software restart of the device. The device will reboot and reconnect to the network automatically.

#### :tabler-refresh-dot: Factory Reset

Resets all settings to factory defaults, including:
- WiFi configuration
- User accounts
- MQTT settings
- Device and alarm line configurations
- All other custom settings

!!! danger "Permanent Action"
    Factory reset cannot be undone. All configuration data will be permanently erased. The device will restart with default system settings (from `factory_settings.ini`) and not Genius PLus X related configuration.

## :tabler-cpu: Radio (CC1101)

The CC1101 page provides runtime SPI pin configuration for the CC1101 radio transceiver, lets you switch the radio off for a limited time and shows what the reception counted. This page is only accessible to administrators.

![Radio (CC1101)](../assets/images/software/gg-system-cc1101.png)

### Top-Bar Radio Indicator

The radio status is reflected by a persistent icon in the navigation bar that links to this page from anywhere in the interface:

| Icon | Meaning |
|------|---------|
| :tabler-loader-2: | Loading - radio status not yet received |
| :tabler-ear: | Radio listening (RX) - normal operating state |
| :tabler-building-broadcast-tower:{ style="color: #2196f3" } | Radio transmitting (TX) |
| :tabler-ear-off:{ style="color: #f44336" } | Radio switched off for a limited time - see [Radio Off](#radio-off) |
| :tabler-loader-2:{ style="color: #2196f3" } | Radio initializing |
| :tabler-alert-hexagon-filled:{ style="color: #f44336" } | Radio error - check pin configuration |
| :tabler-settings-off:{ style="color: #f44336" } | Radio not configured |

### Pin Configuration

The SPI bus and GDO signal pins used by the CC1101 transceiver can be changed at runtime without reflashing the firmware. Pin settings are persisted on the gateway and survive reboots.

If the board has predefined wiring presets, a **Wiring** dropdown lets you select one and fills in all pins automatically. Select **Custom** to configure each pin individually.

| Pin | Role |
|-----|------|
| **CSN** | SPI chip select (active low) |
| **SCK** | SPI clock |
| **MOSI** | SPI data from ESP32 to CC1101 |
| **MISO** | SPI data from CC1101 to ESP32 |
| **GDO0** | Packet signal - asserted when a packet has been received |

To change pins:

1. Select a wiring preset or choose **Custom** and pick a GPIO for each pin. Reserved GPIOs are highlighted in red and cannot be selected; strapping pins are highlighted in orange as a caution
2. Click **Test & Save** - the gateway probes the CC1101 over the new pin assignment and saves the configuration if the self-test passes
3. The top-bar radio indicator updates to reflect the new state

!!! warning "Pin conflicts rejected"
    Assigning the same GPIO to two different pins is blocked before any change is applied.

!!! info "Existing installations unaffected (Genius Gateway hardware only)"
    If no pin configuration has been saved, the firmware uses the compile-time defaults from `platformio.ini`. Upgrading from an older firmware leaves pin assignments unchanged until you explicitly apply new ones via this page.

### Radio Off

The radio can be switched off for a limited time. The gateway then neither receives nor transmits:

- no alarms and no status of the smoke detectors come in - an alarm during that time is **not** reported
- alarm line actions and the Signal Probe are refused

This is meant for tests in which a gateway must not react to radio traffic, for example a productive gateway next to a test set-up that sends made-up packets.

To switch the radio off, choose the time (15 minutes to 4 hours) and click **Switch Radio Off**. While it is off:

- every page shows a red banner below the top bar with the remaining time; administrators can switch the radio on again there or on this page
- the top-bar radio indicator shows :tabler-ear-off:{ style="color: #f44336" }
- the *Radio* sensor of the gateway in [Home Assistant](../features/smart-home-integration.md#gateway-device) reads `off`

![Radio (CC1101) while the radio is switched off](../assets/images/software/gg-system-cc1101-radio-off.png)

The banner on another page, here the overview:

![Banner while the radio is switched off](../assets/images/software/gg-radio-off-banner.png)

The radio comes back by itself when the time is up, and with every restart of the gateway - the setting is not stored, so a gateway cannot stay deaf by mistake. It cannot be switched off while a smoke detector is alarming: the end of the alarm would not be heard.

!!! warning "No alarms while the radio is off"
    What the smoke detectors send while the radio is off is lost for the gateway. The states it shows afterwards are those from before; changes during that time (a status flag, an alarm that started and ended) are not caught up.

### Reception

The card **Reception** shows what the gateway counted while receiving since its start. The numbers are refreshed every five seconds while the page is open and start at zero with every restart. What a counter means is behind the :tabler-info-circle: icon next to it.

| Counter | Meaning |
| --- | --- |
| Packets received | Packets read from the radio chip with a correct checksum |
| Of these, repetitions | Copies of the packet before them - the radio modules send a message some hundred times. They are counted, not handled again |
| Packets with a wrong checksum | Packets damaged on the air, for instance by another transmitter. They are dropped |
| Receive buffer overflows | More came in than the radio chip holds. Noise that looks like the start of a long packet does that, too |
| Receiver restarts | The receive buffer was emptied and the receiver started again, after an overflow or a read that failed |
| Packets not handled | Packets that were received, but could not be handed to the task that handles them |
| Packets not sent to logger clients | A client of the [WebSocket logger](../features/websocket-interface.md) did not take the packets as fast as they came |

Wrong checksums, overflows and restarts are normal on a radio band the smoke detectors share with other devices - a few per hour say nothing about the gateway. *Packets not handled* is the one counter that should stay at zero: it is shown in red if it is not.

## :tabler-report-analytics: System Metrics

The System Metrics page provides real-time graphical visualization of system performance over time.

Metrics collection begins when the web interface connects to the device and continues while it remains open, with data displayed as line charts. Charts update automatically as new data arrives via WebSocket.

![System Metrics](../assets/images/software/gg-system-metrics.png)

!!! tip "Performance Monitoring"
    Monitor these metrics to identify resource constraints, memory leaks, or thermal issues. Sudden spikes or trends may indicate problems that need attention.

### Memory (Heap) Usage

Line chart showing:

- **Used**: Amount of heap memory currently allocated (primary line)
- **Max Alloc**: Maximum contiguous block available for allocation (secondary line)

Y-axis scale adjusts to the total heap size.

### PSRAM Usage

Line chart showing PSRAM utilization over time.

!!! info
    This chart is only displayed if PSRAM is available on the device.

### File System Usage

Line chart showing the amount of flash storage used by the file system over time.

### Core Temperature

Line chart showing the ESP32 chip temperature in degrees Celsius over time. Useful for monitoring thermal performance and detecting overheating conditions.

## :tabler-logs: Log

The Log page shows what the gateway writes down about its own work, live, and sets how much of it is written and where it goes. Every signed-in user can read the log; the settings are for administrators.

![Log](../assets/images/software/gg-system-log.png)

### Reading the Log

The page starts with the lines the gateway still holds and adds new ones as they are logged. A line has the time of day, the level - **E**rror, **W**arning, **I**nfo, **D**ebug or **V**erbose -, the part of the firmware it comes from and the message.

- **Show up to** hides the lines above a level - the page starts at Info, so choose Debug or Verbose to see those lines -, **Filter by text** all lines that do not contain the text. Both only change what the page shows.
- Next to them the page tells how many **errors** and **warnings** are among the lines. A click on one of the two shows the lines of that level only; a second click, or a level chosen in **Show up to**, shows all again.
- Below the lines the page tells how many lines the list holds and **since** when. The list is not every line ever logged: it reaches back to the last start of the gateway at most. The log stored under **Flash Memory** reaches further back - that is why it can count errors the list does not show.
- The view follows the newest line. Scroll up to read on in peace; :tabler-arrow-bar-to-down: takes you back.
- :tabler-download: saves the lines shown as a text file - the thing to attach to a bug report.
- :tabler-eraser: empties the view. The gateway keeps its lines.

The gateway holds the log in a buffer of 64 KB in RAM, some hundred lines; older lines make room for new ones, and a restart starts with an empty buffer. Only log files and a syslog server keep more.

After a crash or a restart by a watchdog, the first lines of the log repeat the last lines logged before it.

### Log Level

The **Log Level** decides what the gateway logs at all - for the application and for the libraries it is built on alike. It takes effect when saved, without a restart.

| Level | What is logged |
|-------|----------------|
| Error | What went wrong |
| Warning | ... and what is unusual |
| Info | ... and what the gateway does: start, connections, changes to the settings, alarms. The default |
| Debug | ... and details of the work, including those of the libraries (WiFi, HTTP server, MQTT) |
| Verbose | ... and every step of the application. The libraries log up to Debug - the page says so when Verbose is chosen |

A firmware you built yourself with fewer log lines (`CORE_DEBUG_LEVEL` below 5 in `platformio.ini`) offers the levels up to the one it was built with, here and for the outputs.

!!! note "Debug and Verbose are for finding a fault"
    A gateway with nothing to do logs no line at Info and some hundred lines per minute at Debug and Verbose; a single request to the web interface is about 80 lines. The buffer then holds the last minute at best. Reception of the smoke detectors is not affected by the level: a line is stored in RAM and nothing else, and everything that takes time is done by a task that only runs when nothing else does.

### Outputs

Each output takes the lines up to a level of its own, or none (**Off**). An output cannot get more than the log level lets through - the page says so when it is set higher.

**Serial Port** - the USB port of the gateway. Lines are printed as fast as the connected computer reads them. Without a reader none is printed and nothing waits; a reader that connects gets what the buffer still holds.

**Flash Memory** - the log stored on the gateway, where it is still there after a restart or a power cut. Off by default. The stored log takes up to 512 KB. Once a log is stored, the page shows:

- how many **errors** and **warnings** it holds - whether there is something worth a look - and since when it reaches back
- a gauge with the share of the room that is used. When the room is used up, the gauge turns into a ring :tabler-repeat:: the log goes on and its oldest lines make room for new ones - nothing has to be deleted
- :tabler-download: saves the stored log as one text file, :tabler-trash: deletes it

A factory reset deletes the stored log as well.

!!! warning "Not for good at Debug"
    Writing wears the flash memory. At Info the gateway writes a few lines a day, at Debug and Verbose all the time.

**Syslog Server** - every line as a message to a syslog server in the network: UDP, in the format of RFC 5424, port 514 unless set otherwise. Off by default. The page shows the address the messages go to and how many were sent. What is logged while the network is away - right after a start, before the WiFi connection is there - is sent once it is, so the server gets the log from its first line. *Not sent* counts the lines that had to make room in the log before they could be sent; the server gets a line of its own that says where they are missing.

### Guests

**Guests Read** sets up to which level users without administrator rights read the log - on the page and in the download of the files -, or switches it off for them. The default is Info.

At Debug and Verbose the libraries log details of the network and of every request to the gateway. Access tokens, the values of the headers of a request and the content of a request nobody read are replaced by `***` before a line is stored, for every reader.

## :tabler-bug: Core Dump

The Core Dump page allows you to download diagnostic information captured when the device experiences a crash or exception. This data can be helpful for debugging firmware issues.

![Core Dump](../assets/images/software/gg-system-coredump.png)

### Core Dump Information

A core dump is a snapshot of the device's memory at the moment of a crash, including:

- Register states
- Stack trace
- Memory contents
- Exception cause

### Downloading Core Dumps

If a core dump is available:

1. Click the **Download Core Dump (coredump.bin)** button to download the core dump file to your computer
2. This file can be analyzed using [ESP-IDF tools :material-open-in-new:](https://docs.espressif.com/projects/esp-idf/en/v5.2/esp32/api-guides/core_dump.html) to determine the crash cause

!!! info
    If no core dump is available, the message "No core dump available." is displayed.

## :tabler-database-import: Migrations

The Migrations page shows what automatic config upgrades the gateway has performed across firmware versions. When you flash a new firmware, the gateway may need to transform older config files into the shape the new firmware expects - for example, splitting one combined file into two dedicated ones - and it does so without you having to re-enter anything in the UI.

![Migrations](../assets/images/software/gg-system-migrations.png)

!!! info "Administrator Access Required"
    The Migrations page is only accessible to users with administrator privileges.

### What you see

Every migration the firmware knows about appears on the page in one of four states:

| State | What it means |
|---|---|
| :tabler-circle-check:{ style="color: #4caf50" } **Applied** | The migration ran successfully and is recorded. It will never run again on this device. |
| :tabler-circle-x:{ style="color: #f44336" } **Failed** | Something went wrong while applying. The gateway will normally try again on the next reboot. |
| :tabler-clock:{ style="color: #ff9800" } **Pending** | The migration hasn't run yet but should - it will be applied on the next reboot. |
| :tabler-circle-minus:{ style="color: currentColor; opacity: 0.5" } **Not applicable** | The migration doesn't apply to this device. Typically the old config file it would transform doesn't exist here (e.g. on a fresh install). |

On a device upgraded from an older firmware that needed migration work, you will see Applied rows for the migrations that completed. On a fresh install of the same firmware, those same migrations show as Not applicable instead - there was nothing on disk to convert.

A small **critical** badge appears next to the state when a migration is essential for the gateway to start up safely.

### If something failed

If any migration shows as Failed, a warning banner appears at the top of the page. The gateway normally retries failed migrations automatically on the next reboot. If a migration fails several times in a row, the gateway records it as given up to avoid an infinite retry loop. The **Retry on next reboot** button at the top of the page clears that marker so the gateway will try again after you reboot the device.

Pressing Retry does **not** apply migrations immediately - it only clears the give-up marker. You still need to reboot the device. Migrations are designed so that re-running them after a partial failure is safe.

In the rare case that a *critical* migration fails, the gateway will refuse to boot rather than run with inconsistent configuration. You will see this in the serial log. Recovery typically requires a factory reset or a fresh firmware flash.

## :tabler-refresh-alert: Firmware Update

The Firmware Update page provides two methods for updating the gateway firmware: downloading releases from GitHub or manually uploading firmware files.

![Firmware Update](../assets/images/software/gg-system-firmware.png)

!!! info "Administrator Access Required"
    Firmware update features are only accessible to users with administrator privileges.

### Top-Bar Update Indicator

A persistent icon in the navigation bar shows the current firmware update status. It is only displayed for administrators when the download firmware feature is enabled:

| Icon | Meaning |
|------|---------|
| :tabler-loader-2: | Checking for updates |
| :tabler-cloud-check: | Firmware is up to date - click to re-check |
| :tabler-refresh-alert: | Update available - click to install. [Breaking changes](#breaking-changes) are shown first |
| :tabler-cloud-off:{ style="color: #ff9800" } | The check failed. The tooltip says why: the gateway cannot reach GitHub (check its internet connection), or GitHub's limit of requests is used up (try again at the time named) - click to re-check |

A toast notification appears on a successful re-check only when triggered manually (not during the automatic hourly poll).

!!! info "GitHub's limit of requests"
    Without a login GitHub answers 60 requests an hour per public IP address - shared by everything behind your internet connection that asks GitHub. When the limit is used up, the release check fails until the hour is over; the gateway and its internet connection are fine then.

### :tabler-brand-github: GitHub Firmware Manager

The GitHub Firmware Manager lists all firmware releases published to the project's GitHub repository and lets you install any of them with one click.

#### Release List

Each release row shows the version tag and a list of available firmware assets. When the device's current version is known, the row matching the installed version is highlighted - indicating that version is already running.

#### Build Target Filtering

The device reports its build target (e.g. `seeed-xiao-esp32s3`) as part of the API response. Assets whose filename contains the build target are marked as **compatible**; any others are **incompatible**.

By default only compatible assets are shown. If a release contains incompatible assets a toggle labelled **Hide incompatible build targets** appears above the list. It is checked by default, hiding incompatible assets; unchecking it reveals them.

!!! info "No toggle shown"
    If all assets across all releases are compatible with the device, the toggle is not displayed at all.

#### Installing a Release

1. Find the release you want and click the install button next to the desired `.bin` asset.
2. A confirmation dialog appears listing the target URL.
    - For a **compatible** asset the dialog uses the standard warning style.
    - For an **incompatible** asset the dialog uses a red/error style and warns that the firmware was not built for this hardware variant.
3. Click **Update** (or **Update anyway** for incompatible assets) to start the download. The device fetches the binary from GitHub, writes it to flash, and restarts automatically.

#### Breaking Changes {#breaking-changes}

Some releases change something that needs your attention: entities that Home Assistant creates anew, a setting that is gone, a step to do by hand. The release notes name each of these as a breaking change, and the gateway shows them before it updates.

![Breaking changes before the update to v1.8.0](../assets/images/software/gg-system-firmware-breaking-dialog.png)

- **In the list**: a release with breaking changes carries the icon :tabler-alert-octagon:{ style="color: #e53935" }. A click on it opens the release notes on GitHub.
- **Before the update**: instead of the plain question, a dialog lists the breaking changes of the chosen release **and of every release the update skips** - an update from v1.6.2 to v1.9.0 shows those of v1.7.0, v1.8.0 and v1.9.0, oldest first, each with a link to its release notes. Each breaking change is a section of its own: a click on its heading opens it and closes the one that was open. **Update** can only be clicked after the switch **I have read the breaking changes** is on, and the switch can be set once every section was open - a tick marks those that were.
- **The update button of the header** asks the same way. If the gateway cannot fetch the release notes at that moment, the question says so - read the release notes on GitHub then.
- **Going back** to an older release shows no breaking changes; see [Going Back to an Older Firmware](#going-back-to-an-older-firmware).
- **Home Assistant** installs an update without a further question. The update entity names the versions with breaking changes in its release summary: *Contains breaking changes (v1.8.0) - read the release notes before installing.*

!!! warning "Not for uploaded files"
    The gateway knows the breaking changes from the release notes on GitHub. For a firmware file that is [uploaded](#upload-firmware) it cannot tell which version the file holds and checks nothing - the confirmation dialog says so. Read the release notes of that version and of every version you skip first.

### :tabler-file-upload: Upload Firmware

The Upload Firmware section allows manual installation of firmware files from your local computer.

#### Firmware Validation

The upload service performs several validation checks to ensure firmware safety:

- **File Type Verification**: Only `.bin` (firmware binary) and `.md5` (checksum) files are accepted
- **Firmware Size Check**: Minimum size of 1 MB required (for the `.bin` file) to be recognized as valid firmware
- **Target Hardware Validation**: The firmware header is checked to ensure it matches the device's chip type (ESP32, ESP32-S2, ESP32-C3, or ESP32-S3)

    !!! warning "Target Compatibility"
        Firmware compiled for a different ESP32 chip variant will be rejected during upload. For example, firmware built for ESP32-S3 cannot be uploaded to an ESP32-S2 device.

- **MD5 Checksum**: If an `.md5` file is uploaded before the firmware, the binary is verified against the checksum during upload

#### Supported File Types

- **.bin**: Compiled firmware binary file (minimum 1 MB)
- **.md5**: MD5 checksum file (32-character hex string)

The `.md5` file should contain only the 32-character MD5 hash of the corresponding `.bin` file.

#### Uploading Firmware

To upload firmware manually:

1. **(Optional) Upload MD5 checksum first**:
    - Click **Choose File** and select the `.md5` file
    - The checksum is stored and will be used to verify the firmware

2. **Upload the firmware binary**:
    - Click **Choose File** and select the `.bin` file
    - A confirmation dialog appears: "Are you sure you want to overwrite the existing firmware with a new one?" It also says that [breaking changes](#breaking-changes) are not checked for an uploaded file
    - Click **Upload** to confirm and begin the installation

3. **Firmware Installation**:
    - The device validates the firmware header
    - If an MD5 checksum was provided, the firmware is verified against it
    - The firmware is written to the device's flash memory
    - Upon successful completion, the device automatically restarts and executes the newly installed firmware

!!! danger "Failure Recovery"
    If the firmware validation or flashing fails or the device becomes unresponsive after an update:
    
    - **After upload**: If validation fails (wrong chip type, MD5 mismatch), the upload is rejected and the current firmware remains active
    - **During flashing**: If persisting the new firmware to flash memory fails, the current firmware remains active after restart
    - **After restart**: If the new firmware crashes or fails to boot properly, the device will likely enter a boot loop. Then a manual recovery is required, i.e. flashing a working firmware via USB using the [build and flash instructions](general-setup.md#flash-software).
    
    !!! warning "No Automatic Rollback"
        The firmware does not implement automatic rollback to the previous version. Always test new firmware builds on a development device before updating production devices.

### Going Back to an Older Firmware

An older firmware can be installed the same way as a newer one. Three things to know:

**Going back to v1.7.0 or older - Home Assistant.** From v1.8.0 on a gateway announces its smoke detectors and alarm lines to Home Assistant [under IDs of its own](connections.md#several-gateways). An older firmware announces them under the IDs of before and does not remove those of v1.8.0: while it runs, every smoke detector and alarm line is in Home Assistant twice, both with the same values, and the entity IDs of the ones the older firmware announced end with `_2`. After updating again the gateway removes what the older firmware announced by itself, at its first MQTT connect, and the devices of v1.8.0 go on as they were. Do not delete them in Home Assistant meanwhile - they would be created anew after the update, with the settings made for them in Home Assistant lost.

**Going back to v1.7.0 or older - alarm lines.** From v1.8.0 on the gateway also lists the alarm lines it only heard, as [not registered](../features/alarm-lines-management.md#not-registered). An older firmware does not know that difference: it takes every listed line for its own, offers line tests and fire alarms for it and announces it to Home Assistant. Delete the lines that are not yours on the Alarm Lines page of the older firmware. After updating again nothing has to be adopted anew: which lines are registered is kept in the gateway. The others are listed as not registered again, and the gateway removes them from Home Assistant by itself.

**Going back to v1.6.2 or older - the device list.**
Newer versions store every smoke detector in a file of its own; up to v1.6.2 the device list was a single file. The update leaves that single file where it is and never changes it again. An older firmware therefore finds the smoke detectors **as they were on the day of the update** - detectors added later are missing, and changes made since (locations, status, activity log) are not there.

To take the current list along, [export the smoke detectors](../features/device-management.md#exporting-configuration) before going back and import the file afterwards.

Updating again later needs no preparation. If the older firmware has changed the device list, the gateway takes that list over; if it has not, the gateway goes on with the list it had before going back.
