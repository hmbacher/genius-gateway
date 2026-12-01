---
icon: tabler/device-floppy
---

# Saving the Device List

The list of smoke detectors is the one piece of data the gateway changes by itself, at any time: every status change, every alarm and every activity log entry that arrives over the radio ends up in it. Up to v1.6.2 the list was one file, written as a whole by the task that receives the radio packets. This page describes how it is saved since then, why, and what that changed - in numbers wherever something was measured.

!!! info "Reception was never at risk"
    The radio protocol does not rely on a single transmission: a radio module repeats a status change 315 times within about three seconds, and the other modules of its line forward it (see [Repetition](../reverse-engineering/protocol-analysis.md#repetition) and [Forwarding](../reverse-engineering/protocol-analysis.md#forwarding-repeater-function)). The gateway needs one of those copies. The first message of an event has therefore reached the gateway at any time, in every version - what v1.6.2 missed while it wrote were further copies of a message it already had.

    What is described here is an optimisation for safety without compromise: the gateway no longer leans on that redundancy at all and receives practically every copy, whatever else it is doing. And the list is saved with the least flash wear a change can cause.

All numbers were measured on the Genius Gateway hardware (`gg-v1_0`, 8 MB of PSRAM) with made-up smoke detectors that have a full activity log (50 entries each, about 3.7 KB per detector).

## :tabler-target: What was to be improved

- **The receiving task wrote the file itself**, after the first copy of every frame that changed something, and did not listen meanwhile: 0.2 s with two detectors, 0.8 s with eleven, 3.7 s with fifty. With the lists installations have, that is a fraction of the three seconds a module repeats a message, and a second event that fell into the write was received from its later copies. Only at the design limit - fifty detectors with full activity logs - the write took longer than the repetitions of one module; a second event then depended on the copies the other modules of the line forward. No event is known to have been lost in an installation, but the gateway itself used up the margin the protocol provides.
- **The flash driver stops every task** while it erases or programs a 4 KB block - about 35 ms each time, on both cores, because the cache the code runs through is switched off meanwhile. The radio chip buffers 64 bytes, so each of those stops costs about five copies of a frame, whoever does the writing.
- **One file for everything**: a change of one detector wrote all of them - with fifty detectors 46 blocks of flash for one status flag -, and a file that could not be read cost the whole list.

## :tabler-list-check: Before and after

| | Up to v1.6.2 | Now |
| --- | --- | --- |
| **Reception** | | |
| Who writes a change that came over the radio | The receiving task, at once | A writer task; the receiving task only marks the list as changed |
| Copies of a frame received while its change is written, of 600 sent - 50 detectors | 220 | 598 to 600 |
| The same with 11 detectors | 513 | 598 |
| The same with 2 detectors | 579 | 598 |
| Time the receiving task is busy with the first copy of a status change | The whole write: 0.2 s to 3.7 s | 1.9 ms |
| The first message of an event | Received | Received |
| A second event during the write of the first | Received from its later copies; at the design limit of fifty detectors only from the copies other modules forward | Received from its first copy |
| **Writing** | | |
| What a change of one detector writes | The whole list | The file of that detector |
| Flash wear by a change, in blocks of 4 KB | Grows with the list: 2 with two detectors, about 10 with eleven, 46 with fifty | One or two, whatever the length of the list |
| Flash work for it, fifty detectors | 3.7 s | 0.07 s; about every seventh time 0.7 s and now and then 3.5 s, when the file system tidies up |
| The same including building the JSON and finding what changed | About 4 s | 0.45 s |
| Other tasks while the flash is programmed | All stopped for about 35 ms per block | None stopped on the boards with 8 MB of PSRAM; on the others as before, for one or two blocks instead of 46 |
| Several changes within seconds | One write of the whole list each | One write for all of them |
| Import of a list of fifty | About 4 s | About 6 s |
| Reading the list at the start, fifty detectors | Not measured | 0.7 to 0.8 s |
| **Safety of the data** | | |
| A file that cannot be read | The list is gone - the gateway starts with an empty one | That one detector is gone, and [administrators are told](../features/device-management.md#a-detector-reported-as-lost) until one of them confirms it |
| Power cut during a write | The old list or the new one | The old list or the new one, with [one exception](#what-a-power-cut-leaves-behind) for an import; what the write left behind is removed at the next start |
| Crash or power cut after a radio event | A change is on flash before the next packet is handled | The changes of the last five seconds can be lost - a status flag, an activity log entry. Start and end of an alarm are written at once |
| Restart | Nothing is pending - but an import that is still being written is cut off | What is pending is written first; a write that is under way is waited for |
| Two tasks writing the list at the same time | The slower one can leave an older state on flash | Every state is numbered; the older one leaves the files alone |
| **What it takes** | | |
| Space on the file system, fifty detectors | 188 KB | 250 KB - and after an upgrade the single file of the older version stays next to it (of 1.5 MB) |
| PSRAM | - | About 3.2 MB of 8 MB for code and constants |
| Internal RAM | - | 8 KB for the stack of the writer task |
| Framework code | One generic file writer | About 1000 lines more: writer task, a file per element, index |

The receiving task also no longer prints log lines itself - one line took 17 ms and cost two copies every time. That is part of the 1.9 ms above and described under [What the RX task must not do](memory.md#what-the-rx-task-must-not-do).

## :tabler-settings: How it works now

Three things work together. The first one decides *who* writes and *when*, the second *how much*, the third takes away what even a small write still costs.

### Writer task

The receiving task only marks the list as changed; a task of low priority writes it ([`lib/framework/DeferredWriter.h`](https://github.com/hmbacher/genius-gateway/blob/main/lib/framework/DeferredWriter.h)):

- At the latest **5 seconds** after the first change that is not saved yet. Further changes do not push the write back - they are written with it, one write for all of them.
- The **start and the end of an alarm** (and a detector registered from its alarm) are written at once: a restart right after must not make the gateway forget an alarm that still lasts.
- A **restart** writes what is pending first.
- Changes made **in the web interface or over REST** are written by their own request as before, and the request answers when they are on flash. The import is the exception: it answers first and writes afterwards, because the Home Assistant part of it takes long. A restart asked for in between waits for that write.
- The list is only **copied** under its lock and serialized from the copy: 6.5 ms for fifty detectors instead of 233 ms for building the JSON under the lock, during which the receiving task would wait for the list.
- Every write carries a number counted under the lock of the list. A writer that comes with an older state than the one on flash leaves the files alone.

### A file per smoke detector

The list is kept as a file per detector in `/config/gateway-devices`, next to an index with the order ([`lib/framework/FSSplitStore.h`](https://github.com/hmbacher/genius-gateway/blob/main/lib/framework/FSSplitStore.h)):

```
/config/gateway-devices/_index.json    the order, and a label for each detector (to name one whose file is lost)
/config/gateway-devices/<id>.json      one smoke detector
/config/gateway-devices.json           the single file of the older versions, left as it was
```

A status change, an alarm, a renamed detector writes the one file of that detector. Which files changed is found by a checksum of what each file holds: the list is serialized detector by detector and compared. That is most of the 0.45 s a write takes - computing, not flash - and it runs in the writer task or in the request that made the change, without holding the lock of the list.

**Flash wear.** A block of flash survives a limited number of erase cycles, and every write of the list used to erase and program all the blocks the list fills. Now a change writes the least there is to write: the one or two blocks of the detector it concerns - with fifty detectors a twenty-fifth or less of what it was, and no longer growing with the list. The index is written only when the order or the name of a detector changes, changes that come within five seconds share one write, and the file system spreads the blocks it uses over its whole partition.

The single file stays for [going back to an older firmware](../setup/system.md#going-back-to-an-older-firmware): it holds the list of the day it was split. If an older firmware changes it, the gateway takes it over at the next start.

### Code in PSRAM

On the boards with 8 MB of PSRAM (`gg-v1_0`, `seeed-xiao-esp32s3`) code and constants are copied to PSRAM at start and run from there (`CONFIG_SPIRAM_XIP_FROM_PSRAM`). The cache then stays on while the flash is written, and no task is stopped at all. The board with 2 MB of PSRAM cannot hold the code and the one without PSRAM has none: there the stops remain, one or two per event instead of 46.

### Settings of the file system

Two settings belong to it (`platformio.ini`): the buffers of the file system hold a whole 4 KB block instead of 512 bytes, and it keeps no time stamp per file. With the defaults the import took 18 s, the tidying-up 1 to 3 s and reading the list at start 1.6 s. Reading the files through the `File` class of the Arduino core, which looks a file up three times for one open, took twice as long again - which is why the store uses `open()` / `read()` / `write()` directly.

## :tabler-alert-circle: What a power cut leaves behind

The file system keeps every single file whole: after a power cut it is the old one or the new one, never half of it. A write goes in this order: the files of new and changed detectors, then the index, then removing the files of the detectors that went. So:

- **Cut before the index was written**: the old list counts. A changed detector whose file made it is the changed one. The file of a detector that was being added is not named by the index.
- **Cut after the index was written**: the new list counts. Files of detectors that went may still be there.

Every start reads the files the index names and checks them. Files the index does not name are removed right then. A file that is missing or cannot be read costs that one detector, which is reported. An index that cannot be read is rebuilt from the files of the detectors (their order is lost).

One case is left: an **import** that replaces detectors by others of the same ids and is cut off before the index is written leaves the old list, with those detectors already changed whose files were written.

The regression suite plants these states in the file system of the device under test (`upgrade/test_file_per_detector.py`) and follows every kind of change of the list - import, edits, order, deletions and all of it in a row - with a restart (`device/test_list_persistence.py`).

## :tabler-chart-line: Measurements

Copies of one frame received out of 600, sent 10 ms apart while the change they bring is written (device list as one file):

| Smoke detectors (file) | Up to v1.6.2 | Writer task | Writer task, code in PSRAM |
| --- | --- | --- | --- |
| 2 (7.5 KB) | 579 | 588 | 598 |
| 11 (41 KB) | 513 | 543 | 598 |
| 50 (188 KB) | 220 | 368 | 598 |

The two copies that are missing in the last column were not lost to the flash: at the time of this measurement the receiving task still printed a log line while it handled the first copy. That took 17 ms, the two copies sent meanwhile were dropped, and the fourth one was received again. The line is gone (see [What the RX task must not do](memory.md#what-the-rx-task-must-not-do)).

Measured again without it and with a file per detector, fifty detectors: **600 of 600** for a status change, **598 of 600** for the start and for the end of an alarm, which is written while its copies still come in. Where the two copies of an alarm go has not been looked into yet.

The writer task alone does not make the write harmless (middle column): it turns one long gap into one short gap per block. The file per detector makes the gaps few, the code in PSRAM makes them go away.

What the file per detector costs and saves, with fifty detectors:

| | One file (up to v1.6.2) | A file per detector |
| --- | --- | --- |
| Flash work for one changed detector | 3.7 s | 0.07 s; about every seventh time 0.7 s and now and then 3.5 s |
| The same including building the JSON and finding what changed | about 4 s | 0.45 s |
| Import of the whole list | about 4 s | 6 s |
| Reading the list at start | not measured | 0.7 to 0.8 s |
| Space on the file system | 188 KB | 250 KB |

## :tabler-weight: What it costs

- **Up to five seconds of changes** can be lost in a crash or a power cut - a status flag, an activity log entry. Alarms are not among them, and what was published over MQTT is not affected.
- **The import is slower**: fifty files instead of one. It is the only case in which every file changes at once.
- **Now and then a write takes seconds** although it writes one small file: the file system tidies up its directory. Reception is not affected by it.
- **More space on the file system**, and after an upgrade the old single file on top of it.
- **PSRAM for the code**: 3.2 MB of 8 MB. The System Status shows the remaining 5.2 MB as the size of the PSRAM.
- **More code** that can be wrong: the list is no longer one file that is there or is not, but an index and files that have to fit together.
