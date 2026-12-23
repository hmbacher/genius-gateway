# Configure Genius Gateway

## Integration Level

### Basic Function

The simplest setup that can detect fire alarms from nearby radio-networked Genius Plus X smoke detectors and forward them to a smart home system without explicit configuration of smoke detectors and alarm lines in Genius Gateway is:

- [Basic configuration](general-setup.md) ([WiFi](wifi.md), [MQTT broker](connections.md#mqtt)) has been 
performed
- Processing of alarms from unknown smoke detectors is enabled in the [Gateway Settings](../features/gateway-settings.md#process-alerts-from-unknown-smoke-detectors)
- [Simple Alarm Publishing](connections.md#simple-alarm-publishing) via a central topic is configured (optionally including battery warnings and faults)

### Advanced Integration (Home Assistant Compatible)

If existing radio-networked Genius Plus X smoke detectors are to be integrated as devices in Home Assistant, they must be [added in Genius Gateway](#adding-smoke-detectors).

More details about the possibilities in interaction with Home Assistant are described in [Smart Home Integration](../features/smart-home-integration.md).

Changes to the configuration in Genius Gateway (e.g., adjusting the location) are also synchronized to Home Assistant.

### Alarm Line Functions

Additional functions are available when [alarm lines are configured](#adding-alarm-lines) in Genius Gateway:

- [Line tests](../features/alarm-lines-management.md#start-line-test)
- [Fire alarm tests](../features/alarm-lines-management.md#trigger-fire-alarm)

## Adding Smoke Detectors

### Importing Smoke Detectors

If smoke detectors were previously configured and exported with Genius Gateway, they can be [imported](../features/device-management.md#importing-configuration) again.

### Manually Adding Smoke Detectors

To add smoke detectors, proceed as follows:

1. Twist the smoke detector out of the socket.
2. [Determine the serial number and production date](#determining-serial-numbers-and-production-dates) of the radio module and the smoke detector and write them down
3. [Add the smoke detector](../features/device-management.md#manually-adding-a-new-detector) in the Genius Gateway web interface

Repeat these steps for each smoke detector that should be integrated into Home Assistant.

### Determining Serial Numbers and Production Dates

The Genius Plus X smoke detectors come in two variants, which can be distinguished by the color of the batteries:

- Purple batteries: [older version](#older-smoke-detector-version)
- Blue batteries: [newer version](#newer-smoke-detector-version)

#### Older Smoke Detector Version

On the older smoke detector version, the serial number of the smoke detector is unfortunately covered by the radio module. To read the serial number, the radio module must be temporarily removed.

Meaning of the markings:

- <span class="frame-pink">Serial number</span> and <span class="frame-pink">production date</span> of the smoke detector
- <span class="frame-orange">Serial number</span> and <span class="frame-orange">production date</span> of the radio module

<div class="grid cards" markdown>

-   ![Older Smoke Detector with mounted radio module](../assets/images/hardware/genius/identification/genius-plus-x-old-with-fm-basis-x-frames.png)
    
    **Older detector with mounted radio module**  
    The radio module covers the smoke detector's serial number.

-   ![Older Smoke Detector without radio module](../assets/images/hardware/genius/identification/genius-plus-x-old-without-fm-basis-x-frames.png)
    
    **Older detector without radio module**  
    As soon as the radio module is removed, the smoke detector's serial number is revealed.

</div>

!!! danger "New Commissioning Required"
    When the radio module is removed from the smoke detector, the radio module loses its association with an alarm line. After reading the serial number of the smoke detector and correctly placing the radio module back on the smoke detector, commissioning for alarm line formation must be performed again according to the manufacturer's instructions.

#### Newer Smoke Detector Version

On the newer smoke detector version, the serial number of the smoke detector can be read without removing the radio module.

Meaning of the markings:

- <span class="frame-pink">Serial number</span> and <span class="frame-pink">production date</span> of the smoke detector
- <span class="frame-orange">Serial number</span> and <span class="frame-orange">production date</span> of the radio module

<div class="grid cards" markdown>

-   ![Newer Smoke Detector showing serial number and production date](../assets/images/hardware/genius/identification/genius-plus-x-new-with-fm-basis-x-frames.png)
    
    **Newer detector with mounted radio module**  
    The serial number is perfectly readable on the newer detector version.

-   ![Obtaining the production date from a newer Smoke Detector](../assets/images/hardware/genius/identification/genius-plus-x-new-with-fm-basis-x-dates-frames.png)
    
    **Newer detector with revealed production date**  
    To read the production date more easily, the radio module can be slightly lifted without interrupting the connection between radio module and smoke detector.

</div>

!!! warning "Radio Module Must Remain Securely Connected"
    If the radio module has been lifted too much so that the connection to the smoke detector was interrupted, the radio module has also lost its association with an alarm line. This can be recognized by the fact that the test button of the radio module lights up green-yellow-red after screwing it back into the socket.

    In this case, commissioning for alarm line formation must be performed again according to the manufacturer's instructions.

## Adding Alarm Lines

The gateway lists every alarm line it hears - yours and those of neighbours in radio range. A line becomes a line of the gateway, with line tests and its entities in Home Assistant, when you **adopt** it: you start a line test at one of its smoke detectors, and the gateway hears it. That is the proof that the smoke detectors of the line are in your hands.

1. Log in to the Genius Gateway web interface and open [Alarm Lines](../features/alarm-lines-management.md).
2. If the alarm line is not listed below *Not registered* yet, let the gateway hear it: [find the smoke detectors](../features/radio-survey.md#finding-smoke-detectors) on the Radio Survey page, or read a smoke detector out [acoustically](../features/device-management.md#adding-via-acoustic-readout). A line whose ID you know can also be [added by hand](../features/alarm-lines-management.md#manually-adding-an-alarm-line).
3. Click **Adopt** in the row of the line. The gateway waits 5 minutes.
4. Start a line test at one of the smoke detectors of the line according to the manufacturer's operating instructions:
    - Twist a smoke detector of the alarm line out of the socket
    - Shortly press (< 5 seconds) the red control button on the radio module
5. The dialog tells that the alarm line is adopted. The gateway ends the line test by itself; twist the smoke detector back into the socket.
6. [Edit the alarm line](../features/alarm-lines-management.md#editing-an-alarm-line) and give it a meaningful name.

Repeat the procedure for every alarm line of your own. See [Adopting an Alarm Line](../features/alarm-lines-management.md#adopting-an-alarm-line) for the details.

!!! info "Import"
    [Importing alarm lines](../features/alarm-lines-management.md#importing-alarm-lines-from-file) from a file brings names, line settings and colours back. Whether a line is one of the gateway is not in a file: an imported line that the gateway does not have registered has to be adopted.
