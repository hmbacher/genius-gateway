# Genius Gateway

![Genius Gateway Rendering](docs/assets/images/hardware/gateway/gg-3d-v1.1.png)

## 🔥 What is the Genius Gateway?

The **Genius Gateway** is a reverse-engineered interface for [Hekatron Genius Plus X](https://www.hekatron-brandschutz.de/produkte/rauchmelder/produkte/genius-plus-x) smoke detection systems. It enables real-time monitoring, MQTT integration, and web-based management of Genius smoke detectors without requiring proprietary Hekatron gateways.

### Key Features

- **Fire alarms in real time** - Every alarm of your smoke detectors, at once in the web interface, over MQTT and in Home Assistant
- **Detector status and faults** - Low battery, device and radio faults and dismounting, reported over the air, with an activity log per detector
- **Radio link supervision and range test** - Missing radio modules, last seen and signal strength (FM Pro X), and a range test that shows how well each detector is heard
- **Radio survey with guided discovery** - A map and a matrix of the radio links: how well the gateway hears each smoke detector, which smoke detectors hear each other and where the weak spots of an alarm line are. A guided discovery finds the smoke detectors and alarm lines in range, also those that are not registered yet
- **Smoke detectors and alarm lines** - Acoustic readout, grouping by alarm line and a PDF report; start a line test, commissioning or a fire alarm for a line
- **Home Assistant integration** - Automatic discovery with entities for smoke detectors and alarm lines
- **Open interfaces** - MQTT value tree and simple alarm and fault topics for other smart home systems, REST and WebSocket API
- **Packet visualizer** - Capture, decode and analyze the radio packets

![Radio Survey](docs/assets/images/software/gg-radio-survey.png)

*The Radio Survey: how well the gateway hears each smoke detector, and which smoke detectors hear each other.*

## ⚠️ Important Disclaimer

> **⚠️ USE AT YOUR OWN RISK**
>
> This is a reverse-engineered implementation **NOT AFFILIATED** with Hekatron.
> 
> **You are solely responsible for ensuring compliance with all local regulations regarding RF communication and fire safety systems. The authors assume no liability for any damages or safety issues.**

## 📄 License

This project uses multiple licenses for different components:

| Component | License | Description |
|-----------|---------|-------------|
| **Hardware Design** | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) | PCB designs, schematics, CAD files |
| **Software** | [AGPL-3.0 + Commons Clause](LICENSE) | ESP32 firmware, web interface, all code |
| **Documentation** | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) | All documentation, guides, images |
| **Third-Party** | Various (LGPL, MIT) | ESP32 SvelteKit, Arduino libraries |

> **⚠️ COMMERCIAL USE IS PROHIBITED**
>
> Commercial use is prohibited without explicit permission. All components are licensed for personal and educational purposes only.

For complete license details, see:
- [LICENSE](LICENSE) file in this repository
- [License Documentation](https://hmbacher.github.io/genius-gateway/license/) on GitHub Page

## 🔭 System Architecture

![Genius Gateway](docs/assets/images/doc/gg-systemoverview.svg)

The gateway monitors RF communications between Hekatron smoke detectors and forwards fire alarms to home automation systems via standard protocols (MQTT, HTTP, WebSocket).

## 📖 Documentation Overview

➡️ **Complete documentation is available at [https://hmbacher.github.io/genius-gateway/](https://hmbacher.github.io/genius-gateway/)** ⬅️

The documentation includes:

### Background
- **[Background](https://hmbacher.github.io/genius-gateway/background/)** - Motivation and Introduction

### Reverse Engineering
- **[FM Basis X - PCB](https://hmbacher.github.io/genius-gateway/reverse-engineering/fm-basis-x-pcb/)** - Radio module PCB analysis
- **[FM Basis X - RF](https://hmbacher.github.io/genius-gateway/reverse-engineering/fm-basis-x-rf/)** - Radio module RF transceiver analysis
- **[Protocol Analysis](https://hmbacher.github.io/genius-gateway/reverse-engineering/protocol-analysis/)** - RF communication details
- **[Protocol Captures](https://hmbacher.github.io/genius-gateway/reverse-engineering/protocol-captures/)** - Packet examples and analysis

### Hardware
- **[Hardware](https://hmbacher.github.io/genius-gateway/hardware/)** - PCB design, schematics, and components
- **[Community Hardware](https://hmbacher.github.io/genius-gateway/hardware/community/)** - Designs contributed by users, such as 3D-printable cases

### Setup & Installation
- **[General Setup](https://hmbacher.github.io/genius-gateway/setup/general-setup/)** - Hardware assembly, firmware flashing and basic connectivity settings
- **[Configure Gateway](https://hmbacher.github.io/genius-gateway/setup/configure-gateway/)** - Smoke detectors and alarm lines

### Features & Usage
- **[System Overview](https://hmbacher.github.io/genius-gateway/features/overview/)** - Dashboard and alarm status
- **[Gateway Settings](https://hmbacher.github.io/genius-gateway/features/gateway-settings/)** - Configuration and behavior control
- **[Device Management](https://hmbacher.github.io/genius-gateway/features/device-management/)** - Smoke detector management
- **[Packet Visualizer](https://hmbacher.github.io/genius-gateway/features/packet-visualizer/)** - RF packet analysis
- **[Alarm Lines Management](https://hmbacher.github.io/genius-gateway/features/alarm-lines-management/)** - Alarm line configuration
- **[Radio Survey](https://hmbacher.github.io/genius-gateway/features/radio-survey/)** - Map and matrix of the radio links, guided discovery of smoke detectors and alarm lines
- **[WebSocket Interface](https://hmbacher.github.io/genius-gateway/features/websocket-interface/)** - Real-time logging
- **[Smart Home Integration](https://hmbacher.github.io/genius-gateway/features/smart-home-integration/)** - Home Assistant setup

### API Reference
- **[HTTP API](https://hmbacher.github.io/genius-gateway/api/websocket-events/)** - HTTP endpoints for frontend and monitoring
- **[WebSocket API](https://hmbacher.github.io/genius-gateway/api/websocket-events/)** - Real-time event and packet streaming
- **[MQTT Topics](https://hmbacher.github.io/genius-gateway/api/mqtt-topics/)** - Published MQTT topics

## 🚀 Getting Started

1. **[Review Documentation](https://hmbacher.github.io/genius-gateway/)** - Understand the system architecture
2. **[General Setup](https://hmbacher.github.io/genius-gateway/setup/general-setup/)** - Hardware assembly, firmware installation and basic connectivity
3. **[Configure Gateway](https://hmbacher.github.io/genius-gateway/setup/configure-gateway/)** - Add smoke detectors and alarm lines
4. **[Smart Home Integration](https://hmbacher.github.io/genius-gateway/features/smart-home-integration/)** - Connect to Home Assistant and other Smart Home systems

## 🔧 Development

### Technology Stack

- **Backend**: C++ with Arduino framework and ESP-IDF via PlatformIO
- **Frontend**: SvelteKit with TypeScript and Vite
- **Hardware**: [EasyEDA Pro](https://pro.easyeda.com) for Schematics, PCB design and manufacturing
- **Documentation**: MkDocs with Material theme

### Project Structure

```
genius-gateway/
├── src/                 # C++ backend source code
├── interface/           # SvelteKit frontend application
├── lib/                 # Arduino libraries and dependencies
│   ├── framework/       # ESP32 SvelteKit framework
│   └── PsychicHttp/     # Async HTTP server
├── docs/                # Documentation source (MkDocs)
└── scripts/             # Build and utility scripts
```