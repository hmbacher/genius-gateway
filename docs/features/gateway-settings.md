---
icon: tabler/adjustments
---

# Gateway Settings

This page describes the gateway-specific settings that control how the Genius Gateway processes incoming radio packets and manages smoke detector devices.

!!! info "Access Required"
    Gateway settings require **administrator** privileges to view and modify.

## Overview

The Gateway Settings allow you to configure the automatic behavior of the Genius Gateway when processing radio communications from Hekatron Genius Plus X smoke detectors. These settings determine how the gateway responds to different types of packets and whether it automatically adds newly discovered devices.

![Gateway Settings](../assets/images/software/gg-gateway-settings.png)

## :tabler-adjustments: Gateway Settings

### :tabler-alert-hexagon: Alarming

#### Process alerts from unknown smoke detectors

**Default:** Enabled (recommended)

When enabled, the gateway will automatically add smoke detectors to your device list when they trigger an alarm, even if you haven't manually added them before. This ensures that alarm notifications are never missed from detectors in your wireless network.

**When enabled:**

- Unknown detectors triggering an alarm are automatically added to the device list
- Alarm states from these newly-added detectors are immediately processed and displayed
- MQTT notifications are published for the new devices (if MQTT is enabled)
- You'll be notified of fire alarms from all detectors in range, even newly installed ones

**When disabled:**

- Only pre-configured smoke detectors in your device list can trigger alarms
- Alarm packets from unknown detectors are ignored
- You must manually add detectors before they can send alarm notifications
- Useful for strictly controlled environments where only specific detectors should be monitored

!!! tip "Recommended Setting"
    Keep this **enabled** for maximum safety. It ensures you never miss an alarm from a smoke detector in your network, even if you forgot to add it to the gateway.

!!! warning "Security Consideration"
    When enabled, any Genius Plus X detector in radio range can be automatically added during an alarm. If you need strict control over which detectors are monitored, disable this setting and manually add only authorized devices.

!!! info "Battery warnings and faults"
    This setting only concerns **alarms**. Battery warnings and fault reports ([status changes](../reverse-engineering/protocol-analysis.md#status-change) without the alarm flag) are processed for registered smoke detectors only and never add a detector to the device list - regardless of this setting.

### Alarm Lines {#alarm-lines}

Up to v1.7.0 three settings made an alarm line that the gateway heard in a commissioning, alarm or line test packet a line of the gateway - with line tests, fire alarms and commissioning at the push of a button, also for the smoke detectors of a neighbour in radio range.

They are gone. Every alarm line the gateway hears is put on the [Alarm Lines](alarm-lines-management.md#not-registered) page, below the lines of the gateway, as a line that is *not registered*: it can be looked at, but nothing can be sent for it. It becomes a line of the gateway by [adoption](alarm-lines-management.md#adopting-an-alarm-line) - with a test started at one of its smoke detectors.

## :tabler-file-type-pdf: Report Settings {#report-settings}

The Report Settings control the property information printed on the cover page of the PDF smoke detector report. All three fields are optional - leaving them blank generates a report without a property header.

!!! info "Access Required"
    Report Settings require **administrator** privileges to view and modify.

### Property Name

**Maximum length:** 80 characters

The name of the property or building covered by this gateway - for example, *Mustermann House* or *Office Building A*. Appears as the primary heading on the report cover page.

### Property Address

**Maximum length:** 200 characters

The full postal address of the property. Supports multiple lines (use line breaks as needed). Appears below the property name on the report cover page.

### Customer Name

**Maximum length:** 80 characters

The name of the property owner or responsible person - for example, *Max Mustermann*. Appears alongside the property name and address on the report cover page.

## Related Documentation

- [Device Management](device-management.md) - Managing smoke detectors and generating the PDF report
- [Alarm Lines Management](alarm-lines-management.md) - Managing alarm line IDs and functions
- [Protocol Analysis](../reverse-engineering/protocol-analysis.md) - Technical details about packet types