# Development Insights

This section documents the **non-obvious engineering decisions** behind Genius Gateway - the kind of design rationale that isn't visible from reading the code alone, doesn't belong in user-facing setup docs, and would otherwise live only in commit messages or the author's head.

Each page tackles one constraint of the platform (ESP32 memory, single-bundle frontend, HTTP throughput) and explains how the codebase works around it.

## Pages

### :tabler-cpu-2: [Memory Considerations](memory.md)

How the project fits **50 smoke detectors × 15 Home Assistant entities = 750 sub-entities** into an ESP32-S3 without exhausting internal RAM. Covers the three-layer PSRAM strategy (SDK threshold routing, mbedTLS allocator, explicit `PsramAllocator` on growth collections), the hot-path exception for the CC1101 RX task, observed footprint at the design limit, and what changes when running on a no-PSRAM board.

### :tabler-device-floppy: [Saving the Device List](persistence.md)

How the list of smoke detectors gets to the flash without costing radio packets: a **writer task** instead of the receiving task, **a file per detector** instead of one file for all, and **code in PSRAM** so that a flash write stops no task. With a before-and-after comparison against v1.6.2 - at most 49 of 600 copies of a frame received while a list of fifty detectors is written then, all 600 now -, what a power cut leaves behind, and what the new way costs.

### :tabler-logs: [Logging](logging.md)

How every log line of the application **and of its libraries** is in the firmware and still costs the reception nothing: the task that logs only stores its line in **a buffer in RAM**, one task of the lowest priority carries it to the serial port, to files, to a syslog server and to the web interface - each with **a level of its own**, set on the running device.

### :tabler-list-check: [Testing](testing.md)

How a release is tested: against a **real gateway** with a real broker, a real Home Assistant and a radio simulator, on the ways a user takes - REST, MQTT, the web interface in a browser, frames over the air, real upgrades from old releases. The concept, the stages, the safety rules that keep the tests away from a productive installation, and an overview of what every test file covers.

### :tabler-alert-octagon: [Release Notes](release-notes.md)

How release notes name **breaking changes** - one alert of the kind CAUTION per change - so that the gateway can show them before a firmware update: those of the chosen release and of every release the update skips.

### :tabler-layers-subtract: [Frontend Bundle Strategy](frontend-bundles.md)

Why the SvelteKit frontend is built as a **single bundle** rather than split per route, and how heavy on-demand dependencies (currently pdfmake, ~1.9 MB) are kept out of that bundle by staging them as static assets and loading them via classic `<script>` tags on demand. The trade-off is concurrency vs. eager-load size - covered in detail with the ESP32-side reasoning.
