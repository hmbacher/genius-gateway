---
icon: tabler/logs
---

# Logging

Since v1.8.0 the log of the gateway is complete and adjustable while it runs: every log line of the application, of the Arduino core and of the ESP-IDF libraries is in the firmware, one setting decides which of them are produced, and each output - serial port, files, syslog server, web interface - takes them up to a level of its own. This page describes how that is built and what it costs. For the user's side see [Log](../setup/system.md#log).

## What It Had to Do

- **One level for the whole software.** A fault is rarely in the application alone: a connection that does not come up is explained by what the WiFi, TLS or MQTT library logs. The level set on the device therefore applies to the libraries as it does to the application.
- **Changed on the running device.** Whoever sees a fault cannot be asked to build a firmware first.
- **Never at the expense of the reception.** The radio modules send the copies of a frame 10 ms apart, and the radio chip buffers 64 bytes - a task that keeps the reception waiting for some milliseconds costs copies. Up to v1.7.0 a log line was printed by the task that logged it: 17 ms for a line of 200 characters.

## Build

| Setting | Where | Effect |
| --- | --- | --- |
| `-D CORE_DEBUG_LEVEL=5` | `platformio.ini`, `[env]` | The lines of the application and of the Arduino core are compiled in up to verbose |
| `-D USE_ESP_IDF_LOG` | `platformio.ini`, `[env]` | `ESP_LOGx` and `log_x` go through the log of the ESP-IDF instead of straight to the serial port: one level at run time (`esp_log_level_set`), one output function (`esp_log_set_vprintf`), one format |
| `CONFIG_LOG_MAXIMUM_LEVEL_DEBUG=y` | `custom_sdkconfig` of every environment | The lines of the ESP-IDF libraries are compiled in up to debug. `CONFIG_LOG_DEFAULT_LEVEL` stays at error: that is what is logged before the application starts |

The level is a setting of the running gateway, so there is no need to change the two build flags to get more or less output. What happens if they are changed all the same:

- **A lower `CORE_DEBUG_LEVEL`** leaves the lines above it out of the firmware. The gateway then offers and uses the levels up to it: the settings carry the read-only `max_level` (`LOG_BUILD_MAX_LEVEL`), the Log page lists the levels up to it for the firmware, the outputs and the guests, and a higher level that is sent or was stored by another build is stored as the highest there is.
- **Without `USE_ESP_IDF_LOG`** every line would be printed by the task that logs it, past the buffer - the firmware would look the same and lose frames. `LogBuffer.cpp` stops such a build with an `#error` that says so.

**The libraries stop at debug.** Their verbose lines are the steps of loops that run all the time - the MQTT client looking for data every 20 ms, every access to the flash, every datagram sent. Compiled in, they were 175 lines a second on an idle gateway, pushed everything else out of the buffer within seconds and made the outputs log about themselves (see [The log does not feed itself](#from-a-log-macro-to-an-output)). At verbose level the firmware therefore logs what the libraries log at debug, and every step of the application on top. The application's level is not bound by that of the libraries: `CORE_DEBUG_LEVEL` decides for the code compiled with the application, `CONFIG_LOG_MAXIMUM_LEVEL` for the libraries of the ESP-IDF, and the level set at run time applies to both.

With these lines in it, the log itself and its page the firmware grew by about 100 KB, to 3,089,968 bytes - 252 KB of the app partition are free (the verbose lines of the libraries would be another 9 KB). The fonts of the PDF report gave up 261 KB for it (see [Reduced Fonts](frontend-bundles.md#reduced-fonts)).

Two things go around the log of the ESP-IDF, and both are caught in `LogBuffer.cpp`:

- **The `printf` of the ROM** (`ets_printf`, `log_printf` of the Arduino core, the early logs of the ESP-IDF) writes character by character to wherever it was pointed last. It is pointed at the ring: the characters are collected into lines and stored at debug level.
- **The chip report of the Arduino core.** With debug lines compiled in, the core prints a report about chip, memory and partitions before and after `setup()`, and for it points the `printf` of the ROM at the USB port by itself. There a character waits 100 ms for a reader once the buffer of the port is full - plugged into a computer with no program reading the port, the gateway took three minutes to start. `LogBuffer.cpp` defines the two functions of the report (`printBeforeSetupInfo`, `printAfterSetupInfo`) empty; the linker takes these, and the report of the core stays out of the firmware.

## From a Log Macro to an Output

```mermaid
flowchart LR
    A["ESP_LOGx / log_x<br/>any task"] -->|"level check,<br/>format"| H["LogBuffer<br/>output function"]
    H -->|"copy"| R[("Ring in PSRAM<br/>64 KB")]
    H -->|"copy"| K[("Kept over a restart<br/>4 KB")]
    R --> T["LogService task<br/>priority 1"]
    T --> S["Serial port"]
    T --> F["Block in RAM"] --> W["Writer task"] --> FS[("Files<br/>512 KB")]
    T --> U["Syslog server<br/>UDP"]
    T --> E["Events log / log-guest"]
    R --> G["GET /rest/log"]
```

**The task that logs** does two things. The ESP-IDF checks the level - a line above it costs a comparison. A line that is produced is formatted on the stack of the task and copied into the ring under a spinlock that is held for this one copy. Nothing is printed, nothing allocated, and no output is waited for.

[`LogBuffer`](https://github.com/hmbacher/genius-gateway/blob/main/lib/framework/LogBuffer.h) is that output function and the ring:

- The ring is 64 KB in PSRAM (8 KB without PSRAM) and holds whole lines: level, time and `tag: message`. A full ring gives up its oldest lines.
- Readers have a cursor of their own and read at their own pace. A reader that falls behind loses the lines the ring gave up meanwhile and is told how many.
- Lines logged in an interrupt handler are not stored (counted).
- Some libraries write a line in pieces - the WiFi library the level and tag, then the text, then the line end. The pieces of a task are put together before the line is stored.
- **Access tokens are replaced by `***` before a line is stored** (`LogBuffer::maskSecrets`). Whatever reads the ring later never sees one. At debug level the HTTP server of the ESP-IDF logs the address and every header of each request:
    - A token is recognised by what stands in front of it (`access_token=`, `Bearer `) and by its form (a JSON Web Token starts with `eyJ`).
    - The server logs the address and the header values in the pieces it read them in (128 bytes). A piece can start in the middle of a token, with nothing left to recognise it by - so the lines `processing url = ` and `processing value = ` show `***` only. The names of the headers and the whole address (`received URI = `, token replaced) stay.
    - The body of a request nobody read - refused, or sent to an address that does not exist - is dumped byte by byte by the server. A request that sets a password would have it in there: the dump is replaced as well.
    - The HTTP and WebSocket clients of the ESP-IDF log the `Authorization` header they send; replaced.

**One task carries the lines on** - [`LogService`](https://github.com/hmbacher/genius-gateway/blob/main/lib/framework/LogService.h), priority 1, the lowest above idle: it runs when nothing else has work to do, every 100 ms.

| Output | How | When it cannot keep up |
| --- | --- | --- |
| Serial port | Writes what the port takes at once, the rest in the next pass | Waits at its cursor; with no reader for long, the ring overwrites what it did not print (reported in the output) |
| Files | Formats the lines into a block of 8 KB in RAM; the [writer task](persistence.md) appends the block to the newest file when it is half full, or after 10 s. The files read the ring with a cursor of their own | Waits at its cursor while the block is full - the writer task takes it when it gets to it. A line the ring is about to give up while there is still no room is left out; the file gets a line that says how many are missing there, and the status counts them. When the files are switched off, the lines logged up to then are still written - unless the files are deleted first |
| Syslog | One UDP datagram per line, sent without waiting. While the network is away, the server is not found or the network takes no datagram, the lines wait in the buffer | A line the buffer gives up before it was sent is left out (counted); the server gets a line that says where lines are missing |
| Web interface | Up to 40 lines per event, sent like every event | A client that does not take an event within a second is disconnected, as with every event |

**The log does not feed itself.** What the libraries log about sending a line would be the next line to send. The task of the LogService, the writer task while it writes a log block, and the HTTP server while it answers a log request are limited to info level for that time (`LogBuffer::limitTask`, `LogBuffer::Quiet`) - the lines above are not produced.

What cannot be limited is what the HTTP server logs before it knows what a request is for: at debug level about 80 lines per request - how it read the request, every header, and every address it compared. The ring holds the lines of a dozen requests then.

And what other tasks log about the work an output gives them - which is why the libraries stop at debug. With their verbose lines compiled in, the network stack logged about five lines for a UDP datagram: with the syslog server at verbose an idle gateway logged 970 lines a second instead of 175, each line sent made the next five. At debug level it logs none for a datagram, and a syslog server at verbose changes nothing about the ten lines a second an idle gateway logs (see [What It Costs](#what-it-costs)).

A reader below the level of the firmware steps over the lines above its level inside the ring, without a copy (`LogBuffer::read(..., highest)`), so an output set to warnings is not kept busy by a firmware that logs at debug. And the Log page asks for nothing while it is open: new lines and the state of the outputs (`log-status`) come as events over the connection it has anyway, and a request is made only to catch up on lines it missed.

## Log Files

The files are a ring of eight files of 64 KB in `/log` (`log-000001.txt`, ...). A block is appended to the newest; a full file starts the next one, and the oldest is removed when there are more than eight or when the file system has less than 192 KB left. The files take every level, like the other outputs.

A line in a file has the time of day once the clock is set, before that the seconds since the start:

```
I (2026-12-11 10:31:48.123) WiFiSettingsService: WiFi connected
W (+12.345) HAService: publishAll() called but MQTT is not connected
```

## The Last Lines Before a Crash

What is logged right before a crash reaches no output - the task that carries the lines on never gets to run again. Every line is therefore stored a second time, in 4 KB of internal RAM that a restart does not clear (`__NOINIT_ATTR`). After a restart that was not asked for - a crash, a watchdog, a supply voltage that was too low - the gateway logs these lines again, as warnings behind a line that names the reason, and so they reach the serial port, the files and the syslog server after all. After switching on the memory holds nothing of use; that is recognised and nothing is logged.

## What It Costs

Measured on a gateway with PSRAM (`gg-v1_0`), 2026-12-11.

**The reception.** A radio module sends the copies of a frame 10 ms apart. [`rf/test_reception_while_logging.py`](https://github.com/hmbacher/genius-gateway/blob/main/tests/regression/rf/test_reception_while_logging.py) sends 300 copies and counts those that reach a logger client, with every output switched on: the serial port, the files and a syslog server at verbose, and a reader of the `log` events.

| Level of the firmware | Copies received | Longest time between two copies read | Lines logged meanwhile |
| --- | --- | --- | --- |
| Info | 300 of 300 | 10.7 ms | 3 |
| Debug | 300 of 300 | 10.4 ms | about 480 |
| Verbose | 300 of 300 | 10.4 ms | about 640 |
| Verbose, an alarm (written to flash at once) | 300 of 300 | 10.5 ms | |

The radio chip buffers 64 bytes; the test fails if two copies are read more than 30 ms apart.

**Lines per second on an idle gateway**

| Level of the firmware | No output | Event reader | Syslog at that level | Files at that level |
| --- | --- | --- | --- | --- |
| Info | 0 | 0 | 0 | 0 |
| Debug | 10 | 10 | 11 | 11 |
| Verbose | 11 | 22 | 10 | 11 |

One measurement of ten seconds differs from the next - single ones went up to 30 lines a second. With the verbose lines of the libraries compiled in, the last row was 175 to 215, and 970 with a syslog server at verbose.

**What the outputs take.** No line was left out of the files in these runs, at any level of the firmware, and the network took every line for the syslog server. (With the verbose lines of the libraries the files lost 3,500 of 8,900 lines of one run at verbose level: the ring was filled once a second.) Should a line be missing, it is counted, and the file says where.

**One HTTP request** is about 80 lines at debug level (above). The ring of 64 KB holds about 1,000 lines.

**Memory:** 64 KB of PSRAM for the ring, 16 KB for the two blocks of the files, 4 KB of internal RAM for the lines kept over a restart, and a task with a stack of 6 KB.

Not measured on a device: the lines after a crash (there is nothing in the firmware to make it crash on request).
