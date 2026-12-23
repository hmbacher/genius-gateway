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

- **The receiving task wrote the file itself**, after the first copy of every frame that changed something, and did not listen meanwhile: 0.3 s with two detectors, 1.3 s with eleven, 5.5 to 6 s with fifty. With the lists installations have, that is a part of the three seconds a module repeats a message, and a second event that fell into the write was received from its later copies. Only at the design limit - fifty detectors with full activity logs - the write took longer than the repetitions of one module; a second event then depended on the copies the other modules of the line forward. No event is known to have been lost in an installation, but the gateway itself used up the margin the protocol provides.
- **The flash driver stops every task** while it erases or programs a 4 KB block - about 35 ms each time, on both cores, because the cache the code runs through is switched off meanwhile. The radio chip buffers 64 bytes, so each of those stops costs about five copies of a frame, whoever does the writing.
- **One file for everything**: a change of one detector wrote all of them - with fifty detectors 46 blocks of flash for one status flag -, and a file that could not be read cost the whole list.

## :tabler-list-check: Before and after

| | Up to v1.6.2 | Now |
| --- | --- | --- |
| **Reception** | | |
| Who writes a change that came over the radio | The receiving task, at once | A writer task; the receiving task only marks the list as changed |
| Copies of a frame received while its change is written, of 600 sent - 50 detectors | 1 to 49 | 600 |
| The same with 11 detectors | 460 to 479 | 600 |
| The same with 2 detectors | 563 to 572 | 600 |
| Longest pause between two copies read from the radio chip | 6 s | 11 ms |
| The second and the third copy of a change | Lost every time - cut off by the receiving task itself, see [Measurements](#measurements) | Received |
| Time the receiving task is busy with the first copy of a status change | The whole write: 0.3 s to 6 s | As with every copy: it reads the packet and hands it on |
| Who handles a packet - device list, alarm lines, MQTT | The receiving task | A task of its own, right below it in priority |
| The whole device list is read over REST meanwhile (it is locked for about 0.2 s each time) | - | No copy lost; with the receiving task still handling the packets, one event in three lost 4 to 20 copies |
| The first message of an event | Received | Received |
| A second event during the write of the first | Received from its later copies; at the design limit of fifty detectors only from the copies other modules forward | Received from its first copy |
| **Writing** | | |
| What a change of one detector writes | The whole list | The file of that detector |
| Flash wear by a change, in blocks of 4 KB | Grows with the list: 2 with two detectors, about 10 with eleven, 46 with fifty | One or two, whatever the length of the list |
| Writing it, fifty detectors | 5.5 to 6 s, in the receiving task | 0.45 s in the writer task - 0.11 s of it flash work; about every third time 0.25 s and about every tenth 0.4 to 0.6 s, when the file system tidies up |
| Other tasks while the flash is programmed | All stopped for about 35 ms per block | None stopped on the boards with 8 MB of PSRAM; on the others as before, for one or two blocks instead of 46 |
| Several changes within seconds | One write of the whole list each | One write for all of them |
| Import of a list of fifty | Not measured | About 6 s |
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

Saving was the largest of five things the receiving task did and no longer does; the others are described under [What the RX task must not do](memory.md#what-the-rx-task-must-not-do). It no longer prints log lines itself - one line took 17 ms. It no longer empties the receive buffer of the radio chip while the next copy is coming in - that cost the second and the third copy of every change. It no longer sends the packets to the clients of the WebSocket logger itself. And it no longer handles the packets: it reads them from the radio chip and hands them to a task of its own, so that no lock and no network connection can hold up the reception.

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

### v1.6.2 and now

The released v1.6.2 and the firmware described here, on the same device on the same day: the copies of one frame, sent 10 ms apart, counted by a client of the WebSocket logger, which gets every packet with the time it was read from the radio chip. Every event - a status change, the start and the end of an alarm - was sent 600 times, twice for every length of the list.

| | v1.6.2 | Now |
| --- | --- | --- |
| Copies sent (30 events of 600) | 18,000 | 18,000 |
| Copies received | 11,894 | 18,000 |
| Copies lost | 6,106 | 0 |
| Longest pause between two copies read | 5,972 ms | 11 ms |
| The first copy of an event | Received every time | Received every time |

Per event, of 600 copies:

| Smoke detectors | v1.6.2: copies lost | v1.6.2: not listening after the first copy | Now: copies lost |
| --- | --- | --- | --- |
| 2 | 28 to 37 (once 95) | 0.3 to 0.4 s (once 1.0 s) | 0 |
| 11 | 121 to 140 (once 211) | 1.2 to 1.4 s (once 2.1 s) | 0 |
| 50 | 551 to 599 | 5.5 to 6.0 s | 0 |

A frame that changes nothing cost v1.6.2 exactly two copies - the second and the third, see below - and costs none now.

The same while the whole device list is fetched over REST without a pause, as an open web page does it now and then (fifty detectors, 100 copies per event): v1.6.2 received the first copy of each of 16 events and nothing else. With everything described here except the task that handles the packets, 6 of 18 events lost 4 to 20 copies - the first copy waited for the lock of the device list. With that task, all copies of all 18 events were received.

### The steps in between

Copies of one frame received out of 600 while the change they bring is written, with the device list still one file - measured while the changes were made, starting from v1.6.2 with buffered writing (which was never released and is faster than the release: 3.7 s instead of 5.5 to 6 s for fifty detectors):

| Smoke detectors (file) | Receiving task writes (buffered) | Writer task | Writer task, code in PSRAM |
| --- | --- | --- | --- |
| 2 (7.5 KB) | 579 | 588 | 598 |
| 11 (41 KB) | 513 | 543 | 598 |
| 50 (188 KB) | 220 | 368 | 598 |

The two copies that are missing in the last column were not lost to the flash, and they are the same two every time: the second and the third. The copies of a frame follow each other without a pause - the first byte of the next one is in the receive buffer of the radio chip 1.9 ms after the end of the one before. When the receiving task had handled a packet and found data in that buffer, it emptied it. Handling the first copy of a change took 2 to 2.7 ms, so what it found was the second copy coming in: that one was cut off, the read at its end found an empty buffer and restarted the receiver, and the restart missed the beginning of the third. Timers in the receiving task show it step by step; seen from outside, the first copy was read at 0 ms and the next one at 29.6 ms. It was so in every version - up to v1.6.2 the write hid it. The first copy was never affected.

Since then the task takes the packet at the front of the buffer and leaves what follows it, and the receiver is only restarted after the buffer has overflowed.

Two more things came to light while this was measured, both of the same kind - the receiving task waiting for something else. It sent every packet to the clients of the WebSocket logger itself and waited for the network: 17 ms once and 81 ms once in some twenty thousand packets, and the 81 ms cost nine copies. And it handled the packets itself, which takes the lock of the device list: see the measurement under load above. Both are done by tasks of their own now.

What is left is the way to the measuring client: the gateway counts the packets it hands to a logger client, and where a client counted fewer copies than were sent in the measurements above, the gateway had handed out all of them - they arrived late, or the client took nothing for a second and was disconnected.

The writer task alone does not make the write harmless (middle column): it turns one long gap into one short gap per block. The file per detector makes the gaps few, the code in PSRAM makes them go away.

What the file per detector costs and saves, with fifty detectors:

| | One file, buffered writing | A file per detector |
| --- | --- | --- |
| Flash work for one changed detector | 3.7 s | 0.11 s; about every third time 0.25 s and about every tenth 0.4 to 0.6 s |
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
