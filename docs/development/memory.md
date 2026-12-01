---
icon: tabler/cpu-2
---

# Memory Considerations

Genius Gateway targets ESP32-S3 boards with **8 MB PSRAM** (e.g. Seeed XIAO ESP32-S3). At the design limit of **50 smoke detectors**, the Home Assistant MQTT discovery integration alone creates **850 sub-entities** (17 per detector). The cumulative permanent heap footprint of these objects exhausts the ESP32-S3's internal RAM long before reaching 50 devices.

This page documents the layered memory strategy that keeps the device list, HA framework, and TLS handshake all working under that load, and explains what changes when running on a board without PSRAM.

!!! tip "No PSRAM? It still works"
    The project compiles and runs unchanged on no-PSRAM ESP32-S3 boards (e.g. the `esp32-s3-devkitc-1` environment). With only the ~400 KB of usable internal RAM available, the safe practical ceiling drops to about **10 smoke detectors** - enforced by a `-D GATEWAY_MAX_DEVICES=10` build flag on that environment. See [Running without PSRAM](#running-without-psram) below for the full picture.

## :tabler-target: The problem at scale

The objects that survive between requests - `GeniusDevice` entries in the live list, `HADevice` sub-devices, and the entities of every device - are heap-allocated and **never freed** during normal operation. Each `HAEntityBase` carries a handful of `String` members (object id, component type, name, icon, device class, etc.), so the **per-entity cost** is small individually but accumulates fast.

Without intervention the symptoms appear in this order as device count grows:

1. **20+ devices:** `xSemaphoreCreateMutex()` returns `NULL` during boot - internal heap exhausted before service startup completes.
2. **Smaller counts:** the TLS handshake for GitHub release checks fails with `MBEDTLS_ERR_SSL_ALLOC_FAILED (-32512)` because heap fragmentation drops the largest free block below the working-set size needed by mbedTLS, even when total free internal RAM still looks comfortable.

PSRAM is the obvious answer - there's 8 MB of it sitting almost unused - but routing the right things into it requires both a coarse SDK-level mechanism and finer per-collection intent.

## :tabler-layers-subtract: The layered strategy

Four independent mechanisms work together. Each one alone is insufficient; combined they produce a robust system.

### Layer 1 - SDK-level threshold routing

The `custom_sdkconfig` block in `platformio.ini` (PSRAM environments only) lowers the threshold at which the standard `malloc()` prefers PSRAM over internal RAM:

```ini
CONFIG_SPIRAM_USE_MALLOC=y
CONFIG_SPIRAM_MALLOC_ALWAYSINTERNAL=32
CONFIG_SPIRAM_MALLOC_RESERVE_INTERNAL=8192
CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP=y
```

With `ALWAYSINTERNAL=32`, every allocation **larger than 32 bytes** prefers PSRAM. Only the very small, hot allocations (function-shells, short captures, immediate-mode buffers) stay in fast internal SRAM. This catches almost everything dynamic - `String` content longer than 32 bytes, vector backing stores, struct allocations, JSON document buffers - without any code change. What it does not catch is the subject of [Layer 4](#layer-4-no-copies-of-constant-texts-per-device): many small blocks add up as well.

`TRY_ALLOCATE_WIFI_LWIP=y` additionally pushes WiFi RX/TX and LWIP buffers (~50 KB) into PSRAM, and `RESERVE_INTERNAL=8192` reduces the legacy reservation for in-ISR allocations that this codebase doesn't make.

### Layer 2 - mbedTLS session buffers in PSRAM

The mbedTLS allocator is configured independently from `ALWAYSINTERNAL`. Without explicit routing the TLS working set (~30–50 KB during handshake) competes for internal RAM and fails once the heap is fragmented:

```ini
CONFIG_MBEDTLS_DEFAULT_MEM_ALLOC=n
CONFIG_MBEDTLS_INTERNAL_MEM_ALLOC=n
CONFIG_MBEDTLS_CUSTOM_MEM_ALLOC=n
CONFIG_MBEDTLS_EXTERNAL_MEM_ALLOC=y
```

The four `MBEDTLS_*_MEM_ALLOC` symbols are a Kconfig choice - only one may be active, so the three unused options are explicitly disabled.

### Layer 3 - Explicit PsramAllocator on growth collections

Layer 1 covers everything by size, but it doesn't make design *intent* visible. The header [`lib/framework/PsramAllocator.h`](https://github.com/hmbacher/genius-gateway/blob/main/lib/framework/PsramAllocator.h) provides a standard-compliant `std::allocator` template that allocates explicitly from PSRAM:

```cpp
template <class T> struct PsramAllocator {
    T *allocate(std::size_t n) {
        void *p = psramFound()
            ? heap_caps_malloc(n * sizeof(T), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)
            : nullptr;
        if (!p) p = heap_caps_malloc(n * sizeof(T), MALLOC_CAP_8BIT); // fallback
        if (!p) abort();
        return static_cast<T *>(p);
    }
    /* ... */
};
```

It is used on the collections whose growth is **driven by device count or runtime usage**:

| Collection | File | Purpose |
| --- | --- | --- |
| `GeniusDevices::devices` | [`src/GeniusDevicesService.h`](https://github.com/hmbacher/genius-gateway/blob/main/src/GeniusDevicesService.h) | The live list of configured smoke detectors |
| `ImportSession::staging` | [`src/GeniusDevicesService.h`](https://github.com/hmbacher/genius-gateway/blob/main/src/GeniusDevicesService.h) | Chunked-import staging buffer |
| `HAService::_subDevices` | ESP32-SvelteKit framework | All `HADevice` instances (one per detector) |
| `HAService::_publishCallbacks` / `_unpublishCallbacks` | ESP32-SvelteKit framework | MQTT connect / disconnect callback lists |
| `HADevice::_entities` | ESP32-SvelteKit framework | The HA entities per smoke detector |

The allocator controls where the vector's **backing storage** lives. The contained objects (`HADevice`, `HAEntityBase` subclasses) are still allocated via `std::make_unique` / `new` - those allocations go through the standard heap and are routed by Layer 1's threshold (every such object is well above 32 bytes).

### Layer 4 - No copies of constant texts per device

Layer 1 sorts by size, and that has a blind spot: a block of up to 32 bytes stays in internal RAM, however many of them there are. For an Arduino `String` that means:

| Length of the text | Where it lives |
| --- | --- |
| up to 14 characters | Inside the `String` object itself - no heap block |
| 15 to 31 characters | A heap block of its own, up to 32 bytes: **internal RAM** |
| 32 characters and more | A heap block of its own: PSRAM |

Names, object IDs and icons of Home Assistant entities are exactly of the middle kind: `Smoke Detector State`, `radio_module_serial`, `mdi:clock-check-outline`. Up to v1.6.2 every smoke detector got its own copies of the texts of its 16 sensor definitions - the same texts, once per detector. Measured with 50 detectors:

| | Up to v1.6.2 | Since |
| --- | --- | --- |
| Internal RAM the 50 detectors take | 88.7 KB | 32.3 KB |
| Heap blocks in internal RAM for them | 2,204 (44 per detector) | not counted |
| PSRAM the 50 detectors take (full activity logs) | 268 KB | 224 KB |

Counted at the place where the Home Assistant structures of a detector are created, 2,100 of the 2,204 blocks came from there - 42 per detector, 24 bytes of content on average. The content was only 50 KB; the rest of the 88.7 KB was the bookkeeping of that many blocks. 23 of the 42 were the texts of the sensor definitions. It made no difference whether the Home Assistant integration was switched on, whether a detector had ever been read out, or how long its activity log was (the log lives in PSRAM): the structures are created with the detector.

`HAGroupedSensorPublisher::addSensor()` therefore no longer copies its four texts. It takes string literals and keeps the pointers:

```cpp
diag->addSensor("sensor", "radio_module_serial", "Radio Module Serial", "mdi:barcode",
                HACategory::Diagnostic, [](JsonObject &c) { /* ... */ });
```

The rule that follows for everything that exists once **per device**:

- Constant texts are passed as literals or kept in one shared table - never copied into a `String` member per device.
- A text that has to be a `String` costs nothing extra up to 14 characters.
- Texts that come from the user count as well: a location of 20 characters took three small blocks per detector more than one of 10 characters (it is also the device name and the suggested area in Home Assistant).

## :tabler-cpu: Hot-path exception: CC1101 RX task stack

Layer 1's threshold has one notable downside: **task stacks created via plain `xTaskCreatePinnedToCore` also land in PSRAM**, which adds 3–5× per-access latency. For most tasks (HTTP, MQTT, HA) this is acceptable - they're not real-time. The CC1101 RX task is the exception: it wakes from an ISR-triggered task notification and must read the radio FIFO before the next packet arrives.

[`src/GeniusGateway.cpp`](https://github.com/hmbacher/genius-gateway/blob/main/src/GeniusGateway.cpp) creates this task with the caps-aware API so its stack is forced into internal DRAM:

```cpp
xTaskCreatePinnedToCoreWithCaps(
    this->_rx_packetsImpl, RX_TASK_NAME, RX_TASK_STACK_SIZE,
    this, RX_TASK_PRIORITY, &GeniusGateway::xRxTaskHandle,
    RX_TASK_CORE_AFFINITY,
    MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
```

### Hot-path data accesses

Forcing the stack into internal RAM solves the per-access latency on locals. The remaining question is what *data* the task touches when it runs. Tracing `_rx_packets()` shows that the every-packet path stays almost entirely out of PSRAM:

| Step | Touches | Location |
| --- | --- | --- |
| ISR → `vTaskNotifyGiveIndexedFromISR` | Task notification slot in FreeRTOS TCB | Internal |
| Task wake, `ulTaskNotifyTakeIndexed` | Task stack locals | Internal (forced) |
| `cc1101_receive_data(&packet)` | SPI registers + stack-resident `packet` | Internal |
| `Utils::xorHash()` over packet bytes | Stack only | Internal |
| `_lastPacketHash` compare (uint32_t member) | `GeniusGateway` object in `.bss` | Internal |
| `_wsLogger.logPacket(&packet)` | WebSocket client list (small) | PSRAM-backed but tiny - typically 1–5 entries |
| `cc1101_check_rx_fifo(true)` | SPI status register | Internal |

The only PSRAM touch on every packet is a brief read over the WebSocket client list - a handful of pointer-sized entries, sub-microsecond at PSRAM bandwidth.

The status-change path is rarer (only on `HPT_STATUS_CHANGE` - alarm start/stop, battery low, faults) but *does* access PSRAM-resident data:

- `isSmokeDetectorKnown()` - linear scan of the `devices` vector
- `setAlarm()` / `resetAlarm()` / `applyStatusChange()` - same scan plus a write to the matched entry
- `mqttPublishDeviceState()` - touches `HADevice::_entities` and allocates a JSON document

At 50 devices the scan reads ~10 KB from PSRAM. At ~80 MB/s QPI bandwidth that's ~125 µs vs. ~25 µs from internal SRAM - about **100 µs of overhead** per alarm event.

Measured on the hardware, from the wake-up of the task to its return to the radio (11 detectors):

| Packet | Time in the RX task |
| --- | --- |
| A repeat of a frame (caught by the duplicate filter) | 0.2 ms |
| First copy of a status change | 1.9 ms |
| First copy of a status change, Home Assistant integration on (the state is published) | 3.5 ms |
| First copy of an alarm start or end | 1.9 - 2.9 ms |

All of it fits between two copies of a frame, which follow each other 10 ms apart.

### Why this is safe at 100 Hz

Genius packets repeat with high redundancy - a single physical event typically retransmits **300+ times** as the mesh propagates the announcement. Only the first arrival drives the status-change branch (alarm start/stop, battery low, faults); every subsequent repeat is caught by the `_lastPacketHash` duplicate filter at the top of the RX loop and short-circuits to the cheap log+housekeeping path. Mesh-forwarded copies differ in `Fwd-SN` and `Hops` and do pass the filter, but `setAlarm()` / `resetAlarm()` / `applyStatusChange()` are idempotent - only the first copy changes state and publishes. Sustained reception therefore runs the heavy path at most once per real event, while the 100 Hz packet stream itself stays on the internal-RAM-only fast path.

### What the RX task must not do

Two things that look harmless cost far more than the whole handler, and both were in the RX task up to v1.6.2.

**Writing to flash.** Up to v1.6.2 the device list was one file; with full activity logs it is about 3.7 KB per detector. Writing it took 0.2 s with two detectors, 0.8 s with eleven and 3.7 s with fifty - and the task that receives the packets wrote it itself, after the first copy of every frame that changed something. Every copy sent meanwhile was lost; with fifty detectors that is longer than a radio module repeats a frame, so a second event that fell into the write of the first could be lost for good.

Since then the RX task only marks the file as changed; a **writer task** of low priority writes it ([`lib/framework/DeferredWriter.h`](https://github.com/hmbacher/genius-gateway/blob/main/lib/framework/DeferredWriter.h)):

- At the latest **5 seconds** after the first change that is not saved yet. Further changes do not push the write back - they are written with it, one write for all of them.
- The **start and the end of an alarm** (and a detector registered from its alarm) are written at once: a restart right after must not make the gateway forget an alarm that still lasts.
- A **restart** writes what is pending first. A crash or a power cut can lose the changes of the last five seconds - a status flag, an activity log entry; what was published over MQTT is not affected.
- Changes made **in the web interface or over REST** are written by their own request as before, and the request answers when they are on flash.
- The state is only **copied** under its lock and serialized from the copy: 6.5 ms for fifty detectors instead of 233 ms for building the JSON under the lock, during which the RX task would wait for the list.
- Every write carries a number counted under the lock of the state. A writer that comes with an older state than the one on flash leaves the file alone - two writers of one file can no longer leave the flash with what the RAM does not have any more.

The writer task alone does not make the write harmless: the flash driver stops every task while it erases or programs a 4 KB block - about 35 ms each time, on both cores, because the cache the code runs through is switched off meanwhile. That is one short gap per block instead of one long gap for the whole file. Two more things take care of the gaps:

**A file per smoke detector.** The device list is kept as a file per detector in `/config/gateway-devices`, next to an index with the order ([`lib/framework/FSSplitStore.h`](https://github.com/hmbacher/genius-gateway/blob/main/lib/framework/FSSplitStore.h)). A status change, an alarm, a renamed detector writes the one file of that detector - a block or two instead of 46 for a list of fifty. Which files changed is found by a checksum of what each file holds; new and changed files are written first, the index after them, the files of removed detectors last, so that a power cut at any point leaves a state that can be read: the file system keeps every single file whole, and the list is the old one or the new one depending on whether the index made it. Files the index does not name - a detector that was being added, one whose file was not removed yet - are removed when the list is read at the next start. One case is left: an import that replaces detectors by others of the same ids and is cut off before the index is written leaves the old list with those detectors already changed that were written. A file that cannot be read costs that one detector - [administrators are told](../features/device-management.md#a-detector-reported-as-lost) - and no longer the list. The single file of the older versions stays as it was when the list was split, for [going back to an older firmware](../setup/system.md#going-back-to-an-older-firmware).

**Code in PSRAM.** On the boards with 8 MB of PSRAM (`gg-v1_0`, `seeed-xiao-esp32s3`) code and constants are copied to PSRAM at start and run from there (`CONFIG_SPIRAM_XIP_FROM_PSRAM`). The cache then stays on while the flash is written, and no task is stopped at all. It takes about 3.2 MB of the PSRAM. The board with 2 MB of PSRAM cannot hold the code and the one without PSRAM has none: there the gaps remain, one or two per event.

Copies of one frame received out of 600, sent 10 ms apart while the change they bring is written (device list as one file):

| Smoke detectors (file) | Up to v1.6.2 | Writer task | Writer task, code in PSRAM |
| --- | --- | --- | --- |
| 2 (7.5 KB) | 579 | 588 | 598 |
| 11 (41 KB) | 513 | 543 | 598 |
| 50 (188 KB) | 220 | 368 | 598 |

The two copies that are missing in the last column are lost while the first copy is handled, not while the flash is written. With a file per detector on top the picture is the same - 598 to 600 of 600 with fifty detectors, also for an alarm, which is written while its copies still come in.

What the file per detector costs and saves, measured with fifty detectors with full activity logs:

| | One file (up to v1.6.2) | A file per detector |
| --- | --- | --- |
| Flash work for one changed detector | 3.7 s | 0.07 s; about every seventh time 0.7 s and now and then 3.5 s, when the file system tidies up |
| The same including building the JSON and finding what changed | about 4 s | 0.45 s |
| Import of the whole list | about 4 s | 6 s |
| Reading the list at start | not measured | 0.8 s |
| Space on the file system | 188 KB | 250 KB |

The 0.45 s are mostly computing, not flash: to find the detector that changed, the list is serialized detector by detector and compared with the checksums. That runs in the writer task at low priority (or in the request that made the change) and does not hold the lock of the list.

Two settings of the file system belong to it (`platformio.ini`): its buffers hold a whole 4 KB block instead of 512 bytes, and it keeps no time stamp per file. With the defaults the import took 18 s, the tidying-up 1 to 3 s and reading the list at start 1.6 s. Reading it through the `File` class of the Arduino core, which looks a file up three times for one open, took twice as long again - which is why the store uses `open()` / `read()` / `write()` directly.

**Printing a log line.** One line of 200 characters takes 17 ms on the serial port. The status change printed one - while it held the lock of the device list - and the two copies after it were lost every time; handling the first copy took 18.7 ms instead of 1.9 ms. Whatever the RX task executes logs with `DEFER_LOGx` ([`src/DeferredLog.h`](https://github.com/hmbacher/genius-gateway/blob/main/src/DeferredLog.h)): the line goes into a ring of entries and is printed by another task, with the time and the place it was logged at. The regression suite checks the sources of the functions the RX task runs for direct log output.

### Measuring it

The `GPIO_TEST1` / `GPIO_TEST2` toggles around the packet-handling and WS-logger blocks in `_rx_packets()` are wired up specifically for scoping the RX hot path. Probe them with a logic analyzer to compare before/after numbers if the device count or the heap layout changes meaningfully.

### Future-proofing

The one scaling concern is the **linear scan in `isSmokeDetectorKnown` / `setAlarm` / `resetAlarm` / `applyStatusChange`**: cost grows with device count *regardless* of where the vector lives. Replacing it with a hash lookup (`std::unordered_map<uint32_t, GeniusDevice *>` keyed on smoke alarm ID) would matter more than memory placement once device counts climb. At the current 50-device cap it is not a problem.

## :tabler-chart-line: Observed footprint at the design limit

Measured on the Genius Gateway hardware with 50 configured smoke detectors, each with a full activity log (50 entries), MQTT connected, the Home Assistant discovery of all 850 entities published, the MQTT value tree and the alarm and fault topics switched on. Read from the System Status after a restart, after the device list was read and a detector was saved over REST, a release check against GitHub (TLS handshake), and with two browser pages and an event stream open:

| Metric | Value | Up to v1.6.2 |
| --- | --- | --- |
| Internal RAM free | ~110 KB of 344 KB | ~45-55 KB |
| Internal RAM, lowest free since the start | ~61 KB (reached during the TLS handshake) | ~17 KB |
| Internal RAM max alloc block | ~31 KB | - |
| PSRAM used | ~280 KB (3.4 % of 8 MB) | ~315-345 KB |
| PSRAM used, highest mark | ~750 KB (import of the whole list, a detector saved) | ~750 KB |
| PSRAM taken by code and constants | ~3.2 MB (`gg-v1_0`, `seeed-xiao-esp32s3`) | - |

The largest internal allocation block stays above the ~10 KB working set mbedTLS needs for a handshake. Of the 8 MB of PSRAM the code takes about 3.2 MB (see [Code in PSRAM](#what-the-rx-task-must-not-do)); the System Status shows the remaining 5.2 MB as the size of the PSRAM. Even at the highest mark less than a sixth of that is in use. The device list itself is 185 KB as JSON. The difference to v1.6.2 in internal RAM is [Layer 4](#layer-4-no-copies-of-constant-texts-per-device); the highest mark of the PSRAM was measured before that change.

With an empty device list the same firmware has ~146 KB of internal RAM free and uses ~67 KB of PSRAM.

## :tabler-circle-off: Running without PSRAM

The architecture compiles and runs unchanged on no-PSRAM boards. `PsramAllocator::allocate()` checks `psramFound()` at runtime and falls back to regular `heap_caps_malloc(MALLOC_CAP_8BIT)` when PSRAM is absent. No symbol is conditional on PSRAM being available.

What *does* change is the practical device ceiling. With everything competing for the ~400 KB of usable internal RAM, the safe limit drops sharply. The [`env:esp32-s3-devkitc-1`](https://github.com/hmbacher/genius-gateway/blob/main/platformio.ini) environment (no-PSRAM ESP32-S3-DevKitC-1) overrides the compile-time cap:

```ini
build_flags =
    ${env.build_flags}
    ${esp32-s3-devkitc-1.build_flags}
    -D GATEWAY_MAX_DEVICES=10
```

10 devices is a conservative ceiling that leaves headroom for TLS, MQTT, and WebSocket buffers without fragmentation pressure. If you have a no-PSRAM board and never expect to manage more than a handful of detectors, the default settings are otherwise correct - no further reconfiguration is required.

!!! warning "Boards without PSRAM are not the supported target"
    The default environment (`gg-v1_0`, based on `seeed-xiao-esp32s3`) and the `esp32-s3-devkitc-1-n8r2` variant both have PSRAM. The no-PSRAM `esp32-s3-devkitc-1` environment is kept building and running for development boards that lack PSRAM, but the project is designed around the PSRAM-backed memory model and the full 50-device design target requires PSRAM.

## :tabler-bug: Diagnosing memory pressure

The **System Status** page (see [System :material-arrow-right-thin:](../setup/system.md)) shows internal RAM and PSRAM usage in real time. The two numbers to watch are:

- **Memory free** - total free internal RAM. Should stay above ~40 KB at the design limit.
- **Max alloc** - largest free contiguous internal block. If this drops below ~10 KB the next TLS handshake or large JSON parse may fail even when total free still looks healthy.

A boot-time heap snapshot is logged by `GeniusDevicesService::begin()` for the same numbers plus PSRAM equivalents:

```
heap after begin(): devices=50  internal_free=61124 (largest=35344)
                    psram_free=8367104 (largest=8290304)  total_free=8428228
```

If `largest` in internal RAM falls below the working set of whatever's failing (typically TLS at ~10 KB), the issue is fragmentation rather than total free memory - a hint that something growth-bound is still landing in internal RAM and should be inspected.
