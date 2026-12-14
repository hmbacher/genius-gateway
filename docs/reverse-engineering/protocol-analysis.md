# Protocol Analysis

Deep dive into the Hekatron Genius Plus X communication protocol structure and behavior.

## CC1101 Packet Mode Structure

When the CC1101 operates in packet mode, all CC1101 packets are structured as follows. The packet format is determined by the configuration settings analyzed in the [FM Basis X - RF](fm-basis-x-rf.md) section.

### Basic Packet Structure

Based on the CC1101 configuration, each packet contains the following elements:

| Field | Byte Offset | Size | Content | Description | Configuration Source |
|-------|-------------|------|---------|-------------|---------------------|
| **Preamble** | 0-3 | 4 bytes | 0xAAAAAAAA | Synchronization sequence for clock recovery | MDMCFG1[6:4] = 010 |
| **Sync Word** | 4-5 | 2 bytes | 0xD391 | Packet detection pattern | SYNC1=0xD3, SYNC0=0x91 |
| **Length** | 6 | 1 byte | 0x01-0x3D | Payload length (N bytes, max 59)[^1] | Variable length mode (PKTCTRL0[1:0]=01) |
| **Payload** | 7 to N+6 | 1-59[^1] bytes | Data (whitened) | Application data with whitening applied. This section contains the [Genius Plus X Packets](#genius-plus-x-packets) | Data whitening ON (PKTCTRL0[6]=1) |
| **CRC** | N+7 to N+8 | 2 bytes | CRC-16 | Error detection checksum over length + payload | CRC enabled (PKTCTRL0[2]=1) |
| **Status** | N+9 to N+10 | 2 bytes | RSSI + LQI | Signal quality metrics appended by receiver | Status append (PKTCTRL1[2]=1) |

*Where N = payload length (1-59 bytes in practice)*

#### Packet Fragmentation

The Genius Plus X system does **not utilize packet fragmentation**. All communication fits within the 59-byte payload limit of a single physical packet, keeping the protocol simple and energy-efficient.

!!! tip "Packet limit and fragmentation"
    While the CC1101 supports variable packet lengths up to 255 bytes in theory, the physical packet size is limited to **64 bytes total**, including length, payload, CRC, and status bytes (but excluding preamble and sync word).

    **Max. application payload =** 64 bytes (max. physical payload) - 1 byte (length) - 2 bytes (CRC) - 2 bytes (status) = **59 bytes**

### Packet Timing

The CC1101 transmits at 38.383 kBaud with GFSK modulation:

- **Bit duration**: 26.045 μs per bit
- **Byte duration**: 208.36 μs per byte  
- **Minimum physical packet**: ~2.50 ms (12 bytes: 4+2+1+1+2+2 = preamble + sync + length + 1 byte payload + CRC + status)
- **Maximum physical packet**: ~14.58 ms (70 bytes: 4+2+1+59+2+2 = preamble + sync + length + 59 bytes payload + CRC + status)
- **Typical Genius Plus packet**: ~3-6 ms (15-30 total bytes including all overhead)

### Data Encoding

The payload undergoes several processing steps:

1. **Data Whitening**: Applied to payload (not preamble/sync) for DC balance
2. **CRC Calculation**: 16-bit CRC-CCITT over length + payload
3. **GFSK Modulation**: ±47.6 kHz deviation around 868.035 MHz carrier

## Genius Plus X Packets

Using the parameters described in [FM Basis X - RF](fm-basis-x-rf.md), it is possible to build a receiver that captures and stores packets from FM Basis X modules.

The packets documented below were received during specific functional scenarios and can be categorized accordingly.

!!! note "No Encryption"
    The Genius Plus communication appears to be unencrypted. This can be observed from the serial numbers that serve as identifiers within the packets and for packet routing.

    Although not all bytes of the packet payload have been identified and understood, the evidence suggests that communication is fundamentally unencrypted, which aligns with the goal of energy-efficient communication that minimizes processing overhead.

### Base Packet Structure

The following table shows the 27 bytes large part of a packet that was recognizable in all examined packets and appears to be part of all packets. Each packet begins with this common part, and depending on the packet type, additional information may be appended.

#### Compact view

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 |
Value (hex) | 02 | XX XX | XX | FF | FF | FF | FF | XX | XX XX XX XX | XX | XX XX XX XX | XX XX XX XX |  XX  | XX | XX | 00 | XX |
Field            | Rem-TX | DL |      Dst-SN       | OL |   Org-SN    | FL |   Fwd-SN    |   Line-ID   | Hops |                   |
```

`DL`, `OL` and `FL` are the [line codes](#line-addressing-fm-basis-x-vs-old-fm-basis) of the addressed line, the originator and the forwarder. The
compact views of the single packets further down show `00` there - the line code A.0 of the FM Basis X modules they
were captured from.

#### Detailed explanation

<div class="pckt-table" markdown> 

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| 0 | 1 | `0x02` | | Unknown, seems to be constant |
| 1-2 | 2 | `CC18 - 0000`<br>(`6.348 - 0`)<br>*little endian* | Rem-TX | **Remaining transmission time.** The radio module repeats every packet for a fixed time window; this field holds the remaining window time in module clock ticks (little-endian), reloaded on each repetition as `remaining = window - elapsed` and counted down toward ~0, at which point the module stops repeating. It is *not* a packet sequence number or counter - see [Repetition](#repetition). |
| 3 | 1 | `XX` / `0xFF` | Dst-Line | **[Line code](#line-addressing-fm-basis-x-vs-old-fm-basis) of the addressed line** - the position of the rotary switches. A module puts its own line code here; `0xFF` addresses every line, as in the [ConfigCheckProbe request](#configcheckprobe). Always `0x00` (A.0) in the packets of an FM Basis X. |
| 4-7 | 4 | `FF FF FF FF`<br>*big endian* | Dst-SN | Serial number of the addressed radio module; `FF FF FF FF` addresses all modules. No other value was observed so far. |
| 8 | 1 | `XX` | Org-Line | [Line code](#line-addressing-fm-basis-x-vs-old-fm-basis) of the radio module that originally sent this packet. |
| 9-12 | 4 | `XX XX XX XX` | Org-SN| Serial number[^2] of the FM Basis X radio module that originally sent this packet<br><br>It does not change when the packet is forwarded - observed on air also in copies passed on a second time (`Hops` `0x0D`). |
| 13 | 1 | `XX` | Fwd-Line | [Line code](#line-addressing-fm-basis-x-vs-old-fm-basis) of the radio module *forwarding* this packet. |
| 14-17 | 4 | `XX XX XX XX`<br>*big endian* | Fwd-SN | Serial number[^2] of the FM Basis X radio module *forwarding* this packet.<br>The *first* packet has identical Org-SN and Fwd-SN fields. If other FM Basis X radio modules forward the packet (acting as routers), they insert their own serial number.
| 18-21 | 4 | `XX XX XX XX`<br>*big endian* | Line-ID | The alarm line ID that this packet should affect.<br>Special IDs:<br>- `00 00 00 00 (0)`: The radio module is not (yet) assigned to any alarm line.<br>- `FF FF FF FF` (4294967295): Broadcast (all alarm lines) |
| 22 | 1 | `0x0F - 0x00`<br>(`15 - 0`) | Hops | **Hop counter.** The originator sends `0x0F`; every module that passes the packet on lowers it by one. Observed on air: `0x0E` in copies passed on by modules that received the original, `0x0D` in copies passed on second hand (a line test sent by a gateway). Packets that are never forwarded keep `0x0F`. See [Forwarding](#forwarding-repeater-function). |
| 23 | 1 | `XX` | | Sequence number - counts up by one with every packet a module originates; a forwarded copy keeps it. It says nothing about the content: in the packets of one module during a network test it read `14` ([mount event](#mount-event): taken off its base), `15` (network test start), … `20` (stop), `21` (put back). |
| 24 | 1 | `XX` | Flags | Bit-fields: `(type & 3) << 5 \| (collective & 1) << 4 \| (fwd_class & 3) << 2 \| (flag01 & 3)`.<br>**Forward class** (bits 2-3): see [Forwarding](#forwarding-repeater-function). **Collective** (bit 4): the packet may cross to other lines as a [collective alarm](#collective-alarm-lines); the originator can set it in status changes and network tests. **flag01** (bits 0-1): `1` for commissioning and in the [mount event](#mount-event) of an old FM Pro taken off its base, `0` for every other frame observed. **Type** (bits 5-6): `2` in most frames, `1` in the radio link supervision and the CommissioningProbe.<br>Observed values: **Alarm Line Commissioning `0x45`**, Line Test / Alarming `0x48`, **Network Test of an old FM Pro with DIP 3 on `0x58`** (collective bit set, see [Tests on old modules](#tests-on-old-modules)), ConfigCheckProbe `0x40`, Supervision Series and CommissioningProbe `0x20` (forward class 0), Module Missing `0x24` (forward class 1). A status change sent as collective alarm would read `0x58` as well; that was not observed in a capture so far. |
| 25 | 1 | `0x00` | | Unknown, seems to be constant |
| 26 | 1 | `XX` | | First byte of the message body - a **family marker**: `0x55` = ConfigCheckProbe, `0x66` = CommissioningProbe / Line test, `0x00` = status change (alarm, faults), `0x33` = radio link supervision. The [message‑type](#message-type-byte) subtype follows at offset 27. |

</div>

### Message Type Byte

The message body starts at **offset 26** with the **message family**, followed at
**offset 27** by the **message type** within that family. Family and type together (with
the packet length as a check) identify the packet type. The type values repeat across the
families - type `0x00` exists in five of them - so the type byte alone is not enough. In
the per-packet detail tables below the type is the offset-27 row (previously annotated
*"Unknown, seems to be constant"*).

<div class="pckt-table" markdown>

| Family<br>`data[26]` | Type<br>`data[27]` | Length | Packet type |
|:----------:|:----------:|:------:|:------------|
| `0x00` | `0x00` | 36 B | [Status Change (Alarming, Battery Low, Faults)](#status-change) |
| `0x66` | `0x00` | 28 B | [CommissioningProbe Request](#commissioningprobe-request) |
| `0x66` | `0x01` | 32 B | [CommissioningProbe Response](#commissioningprobe-response) |
| `0x66` | `0x03` | 37 B | [Alarm Line Commissioning](#alarm-line-commissioning) |
| `0x66` | `0x04` | 29 B | [Line Test / Network Test (Start/Stop)](#line-test-startstop) |
| `0x55` | `0x05` | 29 B | ConfigCheckProbe probe *(tentative; not yet observed in a capture)* |
| `0x55` | `0x06` | 28 B | [ConfigCheckProbe **request**](#configcheckprobe) |
| `0x55` | `0x08` | 36 B | [ConfigCheckProbe **response**](#configcheckprobe) |
| `0x33` | `0x00` | 28 B | [Supervision Series](#supervision-series) (radio link supervision, FM Pro X) |
| `0x33` | `0x01` | 28 B | [Roll Call](#roll-call) (radio link supervision, FM Pro X) |
| `0x33` | `0x02` | 32 B | [Module Missing](#module-missing) (radio link supervision, FM Pro X) |
| `0x33` | `0x03` | 32 B | [Present](#present) (radio link supervision, FM Pro X) *(not yet observed in a capture)* |
| `0x33` | `0x04` | 29 B | [Mount Event](#mount-event) - sent by an old FM Pro when its detector is taken off its base and when it is put back |
| `0x11` | `0x00`, `0x01` | 30 B, 28 B | Sent by the supervision round - [partly understood](#other-telegrams-on-supervised-lines) |
| `0x22` | `0x00` | 33 B | Line clock, sent by the supervision round - [see below](#other-telegrams-on-supervised-lines) |

</div>

!!! note "Why family and type matter for classification"
    Packet length alone is ambiguous: a **36-byte** frame is either a **status change
    (`0x00/0x00`)** or a **ConfigCheckProbe response (`0x55/0x08`)** - classifying purely by
    length can misread a ConfigCheckProbe response as an alarm-stop. The type byte alone is
    ambiguous as well: type `0x00` is the **Status Change** in family `0x00`, the
    **CommissioningProbe Request** in family `0x66` and the **daily supervision series** in
    family `0x33`, the latter two with the same length (28 B). The gateway therefore
    classifies on family and type with the length as a validator (type since v1.5.0, family
    since v1.6.0); packets of a family or type it does not know are shown as unknown.

    The ConfigCheckProbe request (`0x06`), response (`0x08`) and the `0x55` family marker at
    offset 26 were observed in an over-the-air capture of a *Linienabschlusstest*.

### Forwarding (Repeater Function)

Radio modules act as **repeaters**: a module that receives a packet may re-broadcast it so
that packets can reach modules outside the originator's direct range. Forwarding is visible
on the air through two fields of the [common part](#base-packet-structure):

- **`Hops` (offset 22)** starts at `0x0F` on the original transmission and is decremented by
  one on each retransmission, limiting how far a packet propagates.
- **`Fwd-SN` (offset 14–17)** is rewritten to the serial number of the forwarding module,
  while **`Org-SN` (offset 9–12)** keeps the original sender. A forwarded copy can therefore
  be told apart from the original: `Fwd-SN != Org-SN` and `Hops < 0x0F`. A copy with
  `Hops = 0x0E` went through one hand only: its `Fwd-SN` names a module that received the
  original itself, i.e. one that hears the originator. The [Radio Survey](../features/radio-survey.md)
  takes its links between smoke detectors from such copies, too.
- A module passes a packet on **once**, with the first copy it receives. A copy with
  `Hops = 0x0D` therefore only says that its forwarder got a copy that was passed on before
  the original - not that it cannot hear the originator. Both values were observed on air in
  one line test: most modules passed it on with `0x0E`, two with `0x0D`.

A packet is only forwarded when it comes from the module's own line - the line code of the
originator (`Org-Line`, offset 8) equals the module's own line code, and the `Line-ID` matches
or is `FF FF FF FF` - and the hop limit is not yet exhausted (see [Line Addressing](#line-addressing-fm-basis-x-vs-old-fm-basis)). Not every
packet type is relayed: the [ConfigCheckProbe](#configcheckprobe)
and [CommissioningProbe](#commissioningprobe-request) exchanges are **direct-range only** (never forwarded;
they keep `Hops = 0x0F`), whereas status changes (alarms, battery warnings, faults), line tests and commissioning propagate across the line.

Whether a packet may be forwarded at all is decided by its originator: the **forward class** in bits 2-3 of the
`Flags` byte (offset 24). Class 0 is never forwarded, class 1 only within the own line, class 2 within the own line and - as a
[collective alarm](#collective-alarm-lines) - beyond it. This matches every
capture so far: the [Supervision Series](#supervision-series) carries class 0 and was never seen relayed, a status change
carries class 2.

### Repetition

All packets are transmitted multiple times by the radio module. The packets are sent with a period of approximately 10 ms. The repeated packets are identical except for the `Rem-TX` (*Remaining transmission time*) field (see [Base Packet Structure](#base-packet-structure)). This field starts at an individual initial value in the first packet and is decremented with each repetition until it reaches ~0, when transmission stops.

The number of repetitions, the exact period for packet repetitions, as well as the initial value and decrementation slightly differ depending on the packet type:

| Packet Type | Repetitions<br>$N$ | Period Time<br>$T$ | Initial *Rem-TX*<br>$RT_{Start}$ | *Rem-TX* Decrement<br>$\Delta=\frac{RT_{Start}}{N - 1}$ |
|:------------|------------:|-------:|----------------:|:---------:|
| [Alarm Line Commissioning](#alarm-line-commissioning) | 309 x | ~10.06 ms | 6.348 (CC 18) | ~20,6 |
| [Status Change (Alarming, Battery Low, Faults)](#status-change) | 315 x | ~9.85 ms | 6.348 (CC 18) | ~20,2 |
| [Line Test (Start/Stop)](#line-test-startstop) | 370 x | ~8,40 ms | 6.348 (CC 18) | ~17,2 |
| [CommissioningProbe Request](#commissioningprobe-request) | 26 x | ~8,19 ms | 427 (AB 01) | ~17,1 |
| [CommissioningProbe Response](#commissioningprobe-response) | 24 x| ~9,02 ms | 427 (AB 01) | ~18,6 |
| [Supervision Series](#supervision-series) | 26 x | not measured | 427 (AB 01) | ~17,1 *(calculated)* |
| [Module Missing](#module-missing) | 10 - 20 x *(received)* | not measured | 427 (AB 01) | - |

!!! note "Rem-TX decrement"
    It can be observed that the decrement is not constant across packet repetitions but exhibits a certain amount of jitter. This is caused by the higher-resolution underlying timer (the radio module's ~2 kHz clock-tick counter): the remaining transmission time is sampled each iteration and rounded to an unsigned integer when stored in the `Rem-TX` field.

    Furthermore, it is notable that the average decrement approximately equals twice the period time $T$, which corresponds to the count value of a 2 kHz clock. The initial value $RT_{Start}$ thereby corresponds to twice the duration of the entire transmission process (across all repetitions) in milliseconds.

### Specific Packets

The following section describes the structure of specific packets that were received and analyzed in connection with various Genius Plus X functions.

#### Alarm Line Commissioning

The packet described here occurs when functions for commissioning or establishing an alarm line are used, such as initial commissioning, when devices are subsequently added to the alarm line, and possibly other scenarios.

##### Observations

When commissioning is initiated via the radio module of a smoke detector that is already part of an alarm line, the stored alarm line ID is used in both the `Line-ID` and `New Line-ID` fields. This method allows new smoke detectors (i.e., corresponding radio modules that have not yet stored an alarm line ID) to be added to the existing alarm line. For this purpose, commissioning packets are responded to by all radio modules *without* an assigned alarm line ID, as well as *only* by smoke detectors (i.e. their radio modules) that have the same alarm line ID stored (i.e., are part of the initiating alarm line).

When commissioning is initiated via a new radio module (i.e., not yet assigned to an alarm line or assignment deleted), the `Line-ID` field contains the value `00 00 00 00` and a generated alarm line ID is entered in the `New Line-ID` field. All radio modules not yet assigned (i.e., radio modules without a stored alarm line ID) signal their readiness for commissioning and, upon confirmation, store the alarm line ID proposed in `New Line-ID`.

The principle by which new alarm line IDs are generated is not fully understood.

!!! note "Who takes part: line code and Line-ID state"
    A commissioning packet passes the same receive filter as every other packet (see
    [Line Addressing](#line-addressing-fm-basis-x-vs-old-fm-basis)):

    - its **line code** (offset 3) is the one of the module the commissioning was started on. Only modules
      whose rotary switches are set to the same position accept it - an FM Basis X is always A.0;
    - of these, an **unassigned** module (`Line-ID == 0`) adopts the `New Line-ID`, and an **assigned**
      module reacts only to packets on its own `Line-ID`.

    So the rotary position has to be set before the modules are commissioned together. Earlier versions of this page
    said the opposite (the rotary position being metadata that is never compared); that was wrong.

##### Basic properties

- Overall packet length: **37 bytes**
- Repititions: **309** 
- Forwarded within network: **yes**

##### Compact view (complete)

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |    28-31    | 32 | 33 | 34 | 35 | 36 |
Value (hex) | 02 | XX XX | 00 | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | XX XX XX XX |  XX  | XX | 45 | 00 | 66 | 03 | XX XX XX XX | XX | XX | XX | 00 | 00 |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |                        | New Line-ID | Ho | Mi | Se |         |
```

##### Detailed explanation (delta)

<div class="pckt-table" markdown> 

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-26* | *27* | | | *See [Base Packet Structure](#base-packet-structure) for details on the common packet part.* |
| 27 | 1 | `0x03` | Type | Message type - see [Message Type Byte](#message-type-byte). |
| 28-31 | 4 | `XX XX XX XX`<br>*big endian* | New Line-ID | The alarm line ID to be assigned during commissioning.<br><ul><li>When initiated by an already commissioned device: Contains the existing alarm line ID (same as `Line-ID`).</li><li>When initiated by a new device: Contains a newly generated alarm line ID (while `Line-ID` is `00 00 00 00`).</li></ul>See [Observations](#observations) for more details. |
| 32 | 1 | `XX` | Ho(urs) | Hour of the smoke detector's current time in format `0-23`h |
| 33 | 1 | `XX` | Mi(nutes) | Minute of the smoke detector's current time in format `0-59`min |
| 34 | 1 | `XX` | Se(conds) | Second of the smoke detector's current time in format `0-59`s |
| 35 | 1 | `0x00` | | Unknown, seems to be constant |
| 36 | 1 | `0x00` | | Unknown, seems to be constant |

</div>

#### Status Change (Alarming, Battery Low, Faults) {#status-change}

The packets described here announce a change of a smoke detector's **status flags** to all other smoke detectors of an alarm line. The most prominent case is the detection of smoke, which makes all smoke detectors of the alarm line signal it - the exact signaling behavior can be found in the operating instructions. The same packet also announces a low battery, device faults, radio link faults and the dismounting of a smoke detector.

The packet carries the change as a pair of masks over the same 16-bit flag field: the flags newly **set** and the flags newly **cleared**. The flags:

<div class="pckt-table" markdown>

| Flag | Name | Meaning |
|:----:|:-----|:--------|
| `0x0001` | Alarm | Smoke detected - alarm start (set) / alarm stop or silencing (cleared) |
| `0x0002` | Error | Device fault |
| `0x0004` | BattLow | Battery low |
| `0x0008` | Radio | Radio link fault |
| `0x0010` | Mute | A radio link or dismount fault was muted (informational) |
| `0x0020` | Dismount | Smoke detector dismounted from its base - raised by an old FM Pro only, see [Mount Event](#mount-event) |

</div>

The flags are **edge-triggered**: a radio module announces a flag once when it changes (computed as `set = ~current & new`, `cleared = current & ~new`) and never repeats it periodically. A gateway that misses the announcement - e.g. because it was offline - does not learn about the flag until the next change. The FM Basis X measures the battery itself: it is powered from the smoke detector's battery, so its own supply voltage is the detector battery.

##### Observations (alarming)

- Each smoke detector whose smoke sensor detects smoke sends a Start Alarming packet:
    - The `Org-SN` and `Fwd-SN` fields contain the serial number of the **radio module** of the detecting smoke detector
    - The `Start` field contains the value `0x01`
    - The `Stop` field contains the value `0x00`
    - The `Detector` field contains the serial number of the detecting **smoke detector** (not its radio module!)

- Each smoke detector that receives a Start Alarming packet signals the smoke itself (acoustically and optically) and forwards the Start Alarming packet as follows:
    - The serial number of the forwarding radio module is entered in the `Fwd-SN` field
    - The value of the `Hops` field is decremented by `1`

- If the smoke sensor of a detecting smoke detector no longer detects smoke, it sends a Stop Alarming packet as follows:
    - The `Org-SN` and `Fwd-SN` fields contain the serial number of the radio module of the no-longer-detecting smoke detector
    - The `Stop` field contains the value `0x01`
    - The `Start` field contains the value `0x00`
    - The `Detector` field contains the serial number of the *no-longer-detecting* smoke detector (not its radio module!)

- Each smoke detector that receives a Stop Alarming packet stops its own signaling and forwards the Stop Alarming packet as follows:
    - The serial number of the forwarding radio module is entered in the `Fwd-SN` field
    - The value of the `Hops` field is decremented by `1`

        !!! question
            It is not known whether non-detecting but signaling smoke detectors individually store all detecting smoke detectors whose Start Alarming packets they have already received and forwarded, and only stop their own signaling when a Stop Alarming packet has been received from *all* detecting smoke detectors.

- If the test button is pressed on a *signaling* but non-detecting smoke detector, the radio module generates a Stop Alarming packet that silences *all non-detecting* smoke detectors:
    - The `Org-SN` and `Fwd-SN` fields contain the serial number of the radio module of the smoke detector on which the test button was pressed
    - The `Stop` field contains the value `0x01`
    - The `Start` field contains the value `0x00`
    - The `Detector` field contains the serial number of the smoke detector (not its radio module!) on which the test button was pressed
        
        !!! tip
            Because `Detector` does not contain the serial number of a *detecting* smoke detector, another radio module receiving the Stop Alarming packet could evaluate whether it originates from a detecting or "merely" signaling smoke detector.

- If the test button is pressed on a *detecting* smoke detector, the radio module generates a Stop Alarming packet that silences *all* smoke detectors:
    - The `Org-SN` and `Fwd-SN` fields contain the serial number of the radio module of the smoke detector on which the test button was pressed
    - The `Stop` field contains the value `0x01`
    - The `Start` field contains the value `0x00`
    - The `Detector` field contains the serial number of the smoke detector (<span style="color: var(--md-typeset-a-color)">:material-alert-circle-outline: not its radio module!</span>) on which the test button was pressed

!!! danger "Start/Stop Mutual Exclusion"
    The behavior of smoke detectors when both the `Start` field and the `Stop` field are set to `0x01` in a packet is not known.

`Start` and `Stop` are the low bytes of the set and cleared masks - a Start Alarming packet is a status change setting the alarm flag `0x0001`, a Stop Alarming packet one clearing it.

##### Observations (battery low and faults)

- A battery warning was captured as a status change with `set = 0x0004` (BattLow), `cleared = 0x0000` and the serial of the affected smoke detector in `Detector` - mesh-forwarded like an alarm, with `Org-SN` naming the radio module of that smoke detector.
- Device faults (`0x0002`), radio link faults (`0x0008`) and dismounting (`0x0020`) use the same packet with their own flag; a flag that recovers is announced in the cleared mask.

##### Basic properties

- Overall packet length: **36 bytes**
- Repititions: **315** 
- Forwarded within network: **yes**

##### Compact view (complete)

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |  28-29  |  30-31  |    32-35    |
Value (hex) | 02 | XX XX | 00 | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | XX XX XX XX |  XX  | XX | XX | 00 | 00 | 00 |  XX XX  |  XX XX  | XX XX XX XX |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |                        |   Set   | Cleared |  Detector   |
```

##### Detailed explanation (delta)

<div class="pckt-table" markdown> 

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-26* | *27* | | | *See [Base Packet Structure](#base-packet-structure) for details on the common packet part.* |
| 27 | 1 | `0x00` | Type | Message type - see [Message Type Byte](#message-type-byte). |
| 28-29 | 2 | `XX XX`<br><span style="color: var(--md-typeset-a-color)">:material-alert-circle-outline: *little endian*</span> | Set | Status flags newly **set** (see flag table above).<br><br>Low byte = former *Start* field: `0x01` starts a fire alarm. |
| 30-31 | 2 | `XX XX`<br><span style="color: var(--md-typeset-a-color)">:material-alert-circle-outline: *little endian*</span> | Cleared | Status flags newly **cleared** (see flag table above).<br><br>Low byte = former *Stop* field: `0x01` stops or silences alarming. |
| 32-35 | 4 | `XX XX XX XX`<br><span style="color: var(--md-typeset-a-color)">:material-alert-circle-outline: *little endian*</span> | Detector | Serial number of the smoke detector (not its radio module!) whose status changed - e.g. the one that (initially) detected smoke. |

</div>

!!! example "Captured battery warning"
    ```
    02 AE 0A 00 FF FF FF FF 00 83 5F E1 16 00 83 5F E1 15 B7 B7 AA 11 0E 26 48 00 00 00 04 00 00 00 3B F6 A5 82
    ```
    Type `0x00`, set `0x0004` (BattLow), cleared `0x0000`, detector `0x82A5F63B` (2191914555), originated by radio module `0x835FE116` and forwarded by `0x835FE115`.

#### Line Test / Network Test (Start/Stop) {#line-test-startstop}

The line test function can be used to verify or confirm the membership of smoke detectors to an alarm line. When the line test is initiated, all smoke detectors on the same alarm line as the initiating smoke detector signal their presence. The same packet starts a **network test**, which the manufacturer describes as the test across the whole network; the two differ in the test mode byte and in how long the detectors keep signalling.
For more information on performing the line test, please refer to the smoke detector's operating instructions.

The `Line-ID` field contains the ID of the alarm line for which the line test should be started or stopped.

Line tests can be initiated or stopped from the Genius Gateway for known alarm lines. Further details can be found in [Alarm Lines Management](../features/alarm-lines-management.md).

##### Test mode byte - how line test and network test were told apart

The radio modules send exactly three values in byte 28:

| Value | Sent when | Duration of the test |
|:-----:|:----------|:----------------------|
| `0x04` | a test is started in the first of two test states | 15 minutes - as long as the commissioning mode |
| `0x06` | a test is started in the second test state | 30 minutes |
| `0x00` | either test state is left | - |

The manufacturer states that a line test lasts about 15 minutes and a network test about 30 minutes, and the serial protocol between the Genius Port and its radio module knows exactly the test modes *no test*, *line test* and *network test*. The two durations match, which gives the assignment above.

- **Confirmed by captures:** message family `0x66`, type `0x04`, 29 bytes, and the test mode values `0x04` and `0x06` on air.
- **Confirmed on air:** a line test started with the test button of a detector sent `0x04`, a network test started with the button of its radio module `0x06` - on old FM Basis and old FM Pro modules ([#33](https://github.com/hmbacher/genius-gateway/issues/33), see [below](#tests-on-old-modules)).

Up to v1.5.0 Genius Gateway treated byte 28 as a start/stop flag with `0x06` as the start, and its **Start Line Test** action sent `0x06` - by the assignment above a network test. Since v1.6.0 it sends `0x04`.

!!! example "Captured line test start"
    ```
    02 CC 18 00 FF FF FF FF 00 ss ss ss ss 00 ss ss ss ss ll ll ll ll 0F 5B 48 00 66 04 04
    ```
    Family `0x66`, type `0x04`, test mode `0x04` (line test), flags `0x48` (forward class 2). The serial number of the radio module (`ss`) and the alarm line ID (`ll`) are left out.

##### Line test and network test on old modules {#tests-on-old-modules}

Captured on a line of twelve detectors with old FM Basis, old FM Pro and FM Pro X modules, all set to A.1
([#33](https://github.com/hmbacher/genius-gateway/issues/33)). Both tests are started on a detector that is taken off
its base, and the button decides which of the two it is:

- the **test button of the detector** starts a **line test** (test mode `0x04`),
- the **button of its radio module** starts a **network test** (test mode `0x06`).

| Packet | Sent by | Test mode | Flags |
|:--|:--|:--:|:--:|
| Line test start | test button, detector with an old FM Basis | `0x04` | `0x48` |
| Network test start | module button, detector with an old FM Basis | `0x06` | `0x48` |
| Network test start | module button, detector with an old FM Pro, DIP 3 on | `0x06` | `0x58` |
| Stop | module button of a detector with an old FM Pro, while a network test runs | `0x00` | `0x58` |
| Line test start and stop | Genius Gateway, line setting A.1 | `0x04` / `0x00` | `0x48` |

- **Forwarding.** Every module forwarded each start and stop once, with its own line code `01` in `Fwd-Line`. The
  line test of the gateway was forwarded by all twelve modules, start and stop.
- **Collective bit.** Only a network test carries it, and only if DIP switch 3 (*Send Collective Alarm*) of the
  module that starts it is on - then in the start and in the stop alike. A line test is always sent without it. So
  a network test can cross to the [collective alarm lines](#collective-alarm-lines) paired with the sender's line,
  a line test stays in its own line. This is the difference between the two tests apart from the duration; a module
  without DIP switches, like the old FM Basis, sends `0x48` for both. In the captures the bit was only in the
  network test of the old FM Pro. A line test started on a module with DIP 3 on was not captured.
- **Probe exchange after every start.** After a line test or network test start - the line test of the gateway
  included - each module sends a [CommissioningProbe](#commissioningprobe-request) request once it has forwarded the
  start, and every module answers each request it hears. After the gateway's line test each of the twelve modules
  answered all eleven others. So the exchange is not what makes a network test.
- **Ending a line test.** A line test started on a detector was not ended by the test button of another detector, and
  pressing the same test button again sent a new start (with a new sequence number). The stop `0x00` ends either
  test: the reporter got one from the module button of the detector that had started the line test - a network test
  start followed by a stop. The *Stop Line Test* of the gateway sends the same stop.
- **Taken off its base.** A detector with an old FM Pro sends a [mount event](#mount-event) when it is taken
  off its base and when it is put back. Since both tests are started on a detector off its base, these telegrams
  bracket every test started on such a detector.

!!! example "Test packets on the line set to A.1"
    ```
    02 CC 18 01 FF FF FF FF 01 ss ss ss ss 01 ss ss ss ss 56 08 E5 E6 0F D3 48 00 66 04 04
    02 CC 18 01 FF FF FF FF 01 ss ss ss ss 01 ss ss ss ss 56 08 E5 E6 0F CA 48 00 66 04 06
    02 CC 18 01 FF FF FF FF 01 ss ss ss ss 01 ss ss ss ss 56 08 E5 E6 0F 27 58 00 66 04 00
    02 CC 18 01 FF FF FF FF 01 FF FF FF FE 01 ss ss ss ss 56 08 E5 E6 0E 1A 48 00 66 04 04
    ```
    Line test start (test button, old FM Basis), network test start (module button, old FM Basis), stop (module
    button, old FM Pro with DIP 3 on), and the line test start of a Genius Gateway (`FF FF FF FE`) as an FM Pro X
    forwarded it (`Hops` `0E`). Line `0x5608E5E6`, line code `01` (A.1); the serial numbers of the modules (`ss`) are
    left out. Captures by aoswald82.

##### Basic properties

- Overall packet length: **29 bytes**
- Repititions: **370** 
- Forwarded within network: **yes**

##### Compact view (complete)

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |     28     |
Value (hex) | 02 | XX XX | 00 | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | XX XX XX XX |  XX  | XX | XX | 00 | XX | 04 |     XX     |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |                        | Start/Stop |
```

##### Detailed explanation (delta)

<div class="pckt-table" markdown> 

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-26* | *27* | | | *See [Base Packet Structure](#base-packet-structure) for details on the common packet part.* |
| 27 | 1 | `0x04` | Type | Message type - see [Message Type Byte](#message-type-byte). |
| 28 | 1 | `XX` | Test mode | `0x04`: Start a **line test** (about 15 minutes)<br>`0x06`: Start a **network test** (about 30 minutes)<br>`0x00`: Stop the running line or network test |

</div>

#### CommissioningProbe Request

This exchange runs **during commissioning** and **after the start of a line test or network test**. After the initiating module broadcasts the [Alarm Line Commissioning](#alarm-line-commissioning) packet (the line assignment), it - and other involved modules - broadcast a **CommissioningProbe Request**, and every **directly reachable** module replies with a back-addressed [CommissioningProbe Response](#commissioningprobe-response) (`Req-SN` = the requester). It is a **direct-range reachability enumeration** (not forwarded, `Hops = 0x0F`) - a broadcast *"who is reachable?"* - rather than a targeted request/response. (The name reflects the role it was first observed in; the same exchange follows every [line or network test start](#tests-on-old-modules).) Genius Gateway builds its [Radio Survey](../features/radio-survey.md) from the responses it hears.

##### Observations

These packets occur in connection with commissioning. Once the initiating radio module has sent the [Alarm Line Commissioning Packet](#alarm-line-commissioning), these CommissioningProbe Requests are *sometimes* (the exact conditions are not known) additionally transmitted. In my experiments, these requests were answered with [CommissioningProbe Response Packets](#commissioningprobe-response). The radio module serial numbers contained in them did not belong to my own radio modules and were unknown to me.

Since many residential units in my apartment complex are equipped with smoke detectors from the [Hekatron Genius Plus X :material-open-in-new:](https://www.hekatron-brandschutz.de/produkte/rauchmelder/produkte/genius-plus-x){ target=_blank} system, my current assumption is that the [CommissioningProbe Response Packets](#commissioningprobe-response) could originate from smoke detectors (i.e. their radio modules) belonging to my neighbors. It may also specifically be their *unnetworked* smoke detectors, i.e., those that are installed in the base but for which commissioning (to register them in an alarm line) has not been performed.

Furthermore, it appears that each radio module (in its own smoke detector network) that either receives the CommissioningProbe Request or is involved in the ongoing commissioning also sends the CommissioningProbe Request itself (not forwarding it, but initiating it with its own serial number). Each radio module that sent a CommissioningProbe Request itself responded to the other requests with its own [CommissioningProbe Response](#commissioningprobe-response).

On a line of old FM Basis, old FM Pro and FM Pro X modules ([#33](https://github.com/hmbacher/genius-gateway/issues/33)) the exchange followed every [test start](#tests-on-old-modules) - line test and network test started on a detector, and the line test of a Genius Gateway: each module sent a request after it had forwarded the start, and every module answered each request it heard. After a network test start the twelve modules sent 112 responses within about a minute; after the gateway's line test each of them answered all eleven others. Request and response carried `Line-ID` = `FF FF FF FF`, the module's own line code at the offsets 3, 8 and 13 and flags `0x20` (forward class 0). The `Line-ID` is therefore not what limits who answers - which fits the answers from neighbouring installations above and the observation in #33 that detectors of different lines answer each other's requests. By the [receive rule](#receiving) the line code still has to match; that was not checked for this exchange.

!!! tip "Hypothesis"
    Since this packet type is not forwarded by other radio modules, only smoke detectors within direct transmission/reception range of the initiating module can respond. Thus, this part of the protocol could serve to allow smoke detectors to detect all other directly reachable smoke detectors in their vicinity.

    I do not know whether the [Hekatron Genius Plus X :material-open-in-new:](https://www.hekatron-brandschutz.de/produkte/rauchmelder/produkte/genius-plus-x){ target=_blank} system implements **routing** in any way, since I have not found any indication of an *addressed recipient* in the packet structure so far, but such a discovery function could serve to establish **routes** in such a case.

    Perhaps the mechanism is also used to prevent forwarding cycles. There is also no definitive evidence or investigation for this either.

##### Basic properties

- Overall packet length: **28 bytes**
- Repititions: **26** 
- Forwarded within network: **no**

##### Compact view (complete)

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |
Value (hex) | 02 | XX XX | 00 | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | XX XX XX XX |  XX  | XX | XX | 00 | XX | 00 |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |
```

##### Detailed explanation (delta)

<div class="pckt-table" markdown> 

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-26* | *27* | | | *See [Base Packet Structure](#base-packet-structure) for details on the common packet part.* |
| 27 | 1 | `0x00` | Type | Message type - see [Message Type Byte](#message-type-byte). |

</div>

#### CommissioningProbe Response

Like [CommissioningProbe Requests](#commissioningprobe-request) it is not confirmed that this packet is actually the response to a previous request for discovering smoke detectors. Rather, this designation was chosen based on conclusions drawn from the observed packets and protocol behavior.

##### Observations

Radio modules seem to respond with this packet to a previous [CommissioningProbe Request](#commissioningprobe-request). The `Org-SN` and `Fwd-SN` fields are populated with the serial number of the responding radio module. Additionally, the `Req-SN` field contains the serial number of the requesting radio module. This makes it possible to identify which requesting radio module the response is intended for.

Further details are described in the [CommissioningProbe Request](#commissioningprobe-request) section.

##### Basic properties

- Overall packet length: **32 bytes**
- Repititions: **24** 
- Forwarded within network: **no**

##### Compact view (complete)

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |    28-31    |
Value (hex) | 02 | XX XX | 00 | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | XX XX XX XX |  XX  | XX | XX | 00 | XX | 01 | XX XX XX XX |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |                        |   Req-SN    |
```

##### Detailed explanation (delta)

<div class="pckt-table" markdown> 

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-26* | *27* | | | *See [Base Packet Structure](#base-packet-structure) for details on the common packet part.* |
| 27 | 1 | `0x01` | Type | Message type - see [Message Type Byte](#message-type-byte). |
| 28-31 | 4 | `XX XX XX XX`<br>*big endian* | Req-SN | Serial number of the radio module that sent the original [CommissioningProbe Request](#commissioningprobe-request).<br><br>This field allows the requesting module to identify that this response is directed to its specific request, enabling proper association between requests and responses in environments with multiple simultaneous discovery operations. |

</div>

#### ConfigCheckProbe

A silent, direct-range reachability exchange, observed over the air during a
*Linienabschlusstest*. Unlike the [CommissioningProbe Request/Response](#commissioningprobe-request) the
request is **wildcard-addressed** (line code at offset 3 = `0xFF` = every line, `Line-ID` =
`FF FF FF FF`) and the exchange is **not forwarded** - every frame keeps `Hops = 0x0F`.

##### Observations

- The request is broadcast repeatedly; each directly reachable detector answers once per
  sweep with a 36-byte response carrying its **own** `Org-SN`/`Line-ID` and a small
  status + line code payload - it is *not* back-addressed to the requester like the
  [CommissioningProbe Response](#commissioningprobe-response).
- In one capture a single request sweep drew responses from ~15 distinct radio modules,
  including modules on other `Line-ID`s (neighbouring installations in direct range).
- Both request and response share the constant family marker `0x55` at offset 26, followed
  by the [message type](#message-type-byte) at offset 27 (`0x06` request, `0x08` response).

##### Request

- Overall packet length: **28 bytes**
- Forwarded within network: **no**

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |
Value (hex) | 02 | XX XX | FF | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | FF FF FF FF |  0F  | XX | XX | 00 | 55 | 06 |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |                   | Ty |
```

<div class="pckt-table" markdown>

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-26* | *27* | | | *See [Base Packet Structure](#base-packet-structure). Note the `Dst-Line` byte 3 is `0xFF` (every line), `Line-ID` is broadcast, and byte 26 is the `0x55` family marker.* |
| 27 | 1 | `0x06` | Type | [Message type](#message-type-byte) - ConfigCheckProbe request |

</div>

##### Response

- Overall packet length: **36 bytes**
- Forwarded within network: **no**

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 | 28 | 29 | 30 | 31 | 32 | 33 | 34 | 35 |
Value (hex) | 02 | XX XX | 00 | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | XX XX XX XX |  0F  | XX | XX | 00 | 55 | 08 | 00 | XX | XX | 00 | 60 | 00 | 00 | XX |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |                   | Ty |    | St |    |    |    |    |    | Lv |
```

<div class="pckt-table" markdown>

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-26* | *27* | | | *See [Base Packet Structure](#base-packet-structure). Byte 26 is the `0x55` family marker; `Org-SN` / `Line-ID` are the **responder's own**.* |
| 27 | 1 | `0x08` | Type | [Message type](#message-type-byte) - ConfigCheckProbe response |
| 28 | 1 | `0x00` | | Constant |
| 29 | 1 | `XX` | Status | Per-device status/capability flag (`0x00` or `0x40` observed) |
| 30 | 1 | `XX` | | Not the [line code](#line-addressing-fm-basis-x-vs-old-fm-basis): FM Basis X modules, whose line code is `0x00`, send `0x28` or `0x29` here, modules of another line `0x08` or `0x09`. Meaning not known. The line code of the responder is `Org-Line` at offset 8. |
| 31 | 1 | `0x00` | | Constant |
| 32 | 1 | `0x60` | | Constant |
| 33-34 | 2 | `00 00` | | Constant |
| 35 | 1 | `XX` | Level | Signal strength at which the responder heard the probe, in dBm as a signed byte (e.g. `0xCC` = -52). Observed on air: a few dB above the signal at which the gateway hears the answer, and following it from module to module |

</div>

#### Radio Link Supervision (FM Pro X) {#radio-link-supervision}

FM Pro X radio modules can supervise their line: with DIP switch 5 (*Funkstreckenüberwachung*, off by default) switched
on, the modules of a line check once a day whether all of them are still there. The manufacturer describes it like this
(product information *Funkmodule Basis X und Pro X für Genius Plus X*, 7050611b, issue 26.06.2020):

> Jedes Funkmodul besitzt eine eindeutige Seriennummer. Bei der Inbetriebnahme speichert jedes Funkmodul die Seriennummer
> der Funkmodule, die zu einer Linie zusammengefasst wurden (max. 20 Funk-Teilnehmer pro Linie). [...] Die
> Funkstreckenüberwachung überprüft anhand der Seriennummer täglich, ob alle miteinander vernetzten Funk-Rauchwarnmelder
> noch vorhanden sind. Ist die Linie unvollständig, wird dies über ein akustisches Signal ausgegeben.

The FM Basis X has no DIP switches; according to the same document all these functions are fixed to *off* there.

On the air the supervision shows up as message family `0x33` with four telegrams: the daily
[Supervision Series](#supervision-series), the [Roll Call](#roll-call), the [Module Missing](#module-missing) report and
the [Present](#present) answer. Genius Gateway evaluates the series, the report and the present answer; its packet
visualizer names the roll call *Supervision Roll Call*, the present answer *Module Present* and the line clock
`0x22/0x00` *Line Clock*. The series, the roll call and the report were captured and analysed by [danielrdt :material-open-in-new:](https://github.com/danielrdt){ target=_blank } on a
test line with two FM Pro X modules over 14 days
([raw captures :material-open-in-new:](https://github.com/danielrdt/genius-log/blob/main/docs/captures-radio-link-supervision.md){ target=_blank },
[telegram overview :material-open-in-new:](https://github.com/danielrdt/genius-log/blob/main/docs/genius-telegramme.md){ target=_blank }).
[How it works](#how-it-works) describes the mechanism.

##### What happens when a module goes missing

Timeline of the one complete failure that was captured (one of the two modules unscrewed from its base):

| Time after the first missed series | Telegram | Remark |
|:--|:--|:--|
| 0 | - | The daily series of the removed module does not come |
| about 32 min | `0x11/0x00` | a supervision round starts (the daily check missed a member) |
| + 90 s | `0x22/0x00` | the line clock; the module waits 89 s |
| + 60 s | [`0x33/0x01` Roll Call](#roll-call) | the module waits 59 s; every module that hears it sends its series |
| about 50 min later | [`0x33/0x02` Module Missing](#module-missing) | names the serial number of the missing module (check after the roll call) |
| roughly 10.5 h after the first missed series | [`0x33/0x02` Module Missing](#module-missing) again, 2 min later `0x11/0x01`, 2 s later a [Status Change](#status-change) with set mask `0x0008` | radio link fault - the detector starts to beep (third failed round; rounds are 4 h apart) |
| later, by hand | [Status Change](#status-change), set mask `0x0010` | the fault was muted on the detector |

A line does not recover by itself. After the module was screwed back in, both modules stayed silent - no series, no
"fault cleared" status change. Only a new commissioning brought the daily series back. This matches the manufacturer's
instruction for this fault: *"Netzwerk überprüfen und Funk-Inbetriebnahme neu durchführen."* The reason:
a module that raises the fault switches its own supervision off - no more series, no answers to roll calls, no
further reports - and the supervision never clears the fault itself (see [How it works](#how-it-works)). That the
re-inserted module stayed silent too fits if it had raised the fault as well while it was separated - on a line of two,
each one misses the other.

##### How it works

Times are in seconds - two of them, 89 s and 59 s, match the
captured gaps of 90 s and 60 s.

- **Members.** Each module keeps up to **19** other modules (20 per line with itself), stored in its EEPROM. It learns
  them from the series it hears directly: a known sender is marked as heard, an unknown one is added if it is
  received with at least -99 dBm. Commissioning itself writes no members; the round that follows a commissioning (seen
  in the captures) is where the modules learn each other. Only a received series counts as heard - status changes,
  line tests or relayed telegrams of a module do not.
- **Daily check.** Each module sends its own series - bursts for 910 s, 52 - 179 s apart, i.e. 6 - 8 bursts about
  2 min apart - and then checks whether every member was heard.
- **Round.** If a member was not heard: wait up to 1799 s, send `0x11/0x00`, 89 s later the line clock `0x22/0x00`,
  59 s later the [Roll Call](#roll-call) `0x33/0x01`, then its own series for 910 s. Every module that hears the roll
  call sends its series as well. Then check again.
- **Report.** For each member still not heard: [Module Missing](#module-missing) `0x33/0x02` with its serial number,
  119 s apart, then `0x11/0x01`. Reporters do not coordinate: every module that misses the member reports it. A
  module that does hear it answers with [Present](#present) `0x33/0x03` 0 - 15 s later; whoever receives that and does
  not hear the module itself stops supervising it - the module is there, only out of its own range.
- **Retry and fault.** While a member is missing, a new round starts every 4 h (14399 s). In the third failed round
  the module raises the radio link fault: a status change with set mask `0x0008`, independent of the DIP switches,
  and - unless the detector has muted a fault already - the radio link error flag to its detector. With about 50 min
  per round this puts the reports at about 0:50, 5:40 and 10:30 h after the missed series - as captured. Raising the
  fault **switches the module's supervision off**: no more series, no answers to roll calls, no rounds 4, 5, ...
- **Clearing.** The supervision never clears the fault itself. A new commissioning clears it without a status change
  (no cleared mask). Only a reset on the module - a short press on its button input - sends a status change with
  cleared mask `0x0008` (with `0x0010` if the fault was muted) and restarts the supervision.
- **FM Basis X.** It never supervises its line: without DIP switches the
  switch mask is always 0, so DIP switch 5 is never on.

##### How far this is verified

| Statement | Source |
|:--|:--|
| Supervision is a function of the FM Pro X only | Manufacturer (DIP switch only on the Pro X). An FM Basis X never enables it, as its switch mask is always 0 |
| The modules check each other daily, by serial number | Manufacturer. Captures: one series per module per day; the report names a serial number. That a module keeps up to 19 members, learned from the series it hears, is not visible in the captures |
| The series is not forwarded | Captures (never relayed in 10 days). Its forward class is 0, which is never relayed |
| `0x33/0x02` names the missing module | Captures: three reports, each with the serial number of the module that had been removed |
| `0x33/0x02` is forwarded within the line | **Not observed** (the test line had two modules). Its forward class 1 says so |
| `0x33/0x01` is a roll call, `0x33/0x03` the answer to a report | Not visible in the captures as such. `0x33/0x03` has not been captured yet |
| Timing (89 s, 59 s, bursts, 4 h between rounds, fault in the third round) | Consistent with every captured gap |
| After the fault the module's supervision is off; only a commissioning (silently) or a reset on the module clears the fault | Captures: both modules stayed silent after the failure until a new commissioning. A reset on the module has not been captured |
| A radio link fault follows as status flag `0x0008`, muting as `0x0010` | Captures |
| 26 repetitions | Captures. The initial `Rem-TX` of 427 is the one of the other packets with 26 repetitions |

Not verified on the air: lines with three or more modules, with FM Basis X modules among them, or with several missing
modules - the captures come from one line with two modules. The behaviour described for them (reports from every
module that misses a module, the [Present](#present) answer) is yet to be seen in a capture.

#### Supervision Series {#supervision-series}

The daily sign of life of a module with radio link supervision switched on. Every module of the line sends its own
series; there is no reply. The modules only check whether they hear the series of the others (a heard series
marks its sender as heard, or adds it as a member - see [How it works](#how-it-works)).

##### Observations

- One series per module and day, at 00:03 of a clock the line keeps for itself (it starts at the commissioning and is
  not the local time). A series consists of about 6 - 8 bursts roughly 2 minutes apart, each burst being one packet
  repeated 26 times.
- The start moves about 8 s earlier per day, so the period is slightly below 24 hours.
- The packet is never forwarded and never answered. At the edge of the range single bursts are missed.
- Same length and same type byte as the [CommissioningProbe Request](#commissioningprobe-request) - only the family
  byte tells them apart. Up to v1.5.0 Genius Gateway showed it as a CommissioningProbe Request.
- For Genius Gateway the series is what makes the supervision useful beyond the fault itself: a module that sends it
  was heard today.

##### Basic properties

- Overall packet length: **28 bytes**
- Repetitions: **26** per burst
- Forwarded within network: **no** (forward class 0)

##### Compact view (complete)

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |
Value (hex) | 02 | XX XX | 00 | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | XX XX XX XX |  0F  | XX | 20 | 00 | 33 | 00 |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |    |Flags|   |Fam.|Type|
```

##### Detailed explanation (delta)

<div class="pckt-table" markdown>

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-25* | *26* | | | *See [Base Packet Structure](#base-packet-structure) for details on the common packet part.* `Org-SN` and `Fwd-SN` are always the sending module, `Hops` is always `0x0F`. |
| 24 | 1 | `0x20` | Flags | Forward class 0 - never forwarded. |
| 26 | 1 | `0x33` | Family | Radio link supervision - see [Message Type Byte](#message-type-byte). |
| 27 | 1 | `0x00` | Type | Supervision series. |

</div>

!!! example "Captured series packet"
    ```
    02 AB 01 03 FF FF FF FF 03 83 A7 C9 0B 03 83 A7 C9 0B A3 1A D9 0B 0F D5 20 00 33 00
    ```
    Module `0x83A7C90B` on line `0xA31AD90B`, flags `0x20`. Capture by danielrdt.

#### Module Missing {#module-missing}

A module reports that it no longer hears another module of its line, and names it by its serial number.

##### Observations

- Seen three times, always after a module had been removed, and always with the serial number of that module.
- It is not the fault itself: in the one complete sequence the first report came well over an hour after the first
  missed series, while the radio link fault ([Status Change](#status-change) with set mask `0x0008`) followed hours
  later, 2 minutes after another report. The report can therefore serve as an early warning - and it is the only
  telegram that says *which* module is missing. The status change carries the serial number of the detector that
  reports the fault, not of the one that is gone.
- 10 - 20 repetitions were received per burst. The initial `Rem-TX` of 427 suggests 26, as for the series; the capture
  was taken at the edge of the range.
- Whether it is forwarded could not be observed on a line with two modules. Its forward class 1 says: within the own
  line, yes.
- Each reporter sends at most three reports per missing module - in rounds about 4 h apart, the third one
  followed by the radio link fault - and then stops, as raising the fault switches its supervision off. Reporters do
  not coordinate: on a larger line every module that misses the module reports it. A module that hears the named
  module answers with [Present](#present).

##### Basic properties

- Overall packet length: **32 bytes**
- Repetitions: **10 - 20** received (26 expected)
- Forwarded within network: **yes**, within the own line (forward class 1) - not observed

##### Compact view (complete)

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |    28-31    |
Value (hex) | 02 | XX XX | 00 | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | XX XX XX XX |  XX  | XX | 24 | 00 | 33 | 02 | XX XX XX XX |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |    |Flags|   |Fam.|Type| Missing-SN  |
```

##### Detailed explanation (delta)

<div class="pckt-table" markdown>

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-25* | *26* | | | *See [Base Packet Structure](#base-packet-structure) for details on the common packet part.* `Org-SN` is the module that reports. |
| 24 | 1 | `0x24` | Flags | Forward class 1 - forwarded within the own line only. |
| 26 | 1 | `0x33` | Family | Radio link supervision - see [Message Type Byte](#message-type-byte). |
| 27 | 1 | `0x02` | Type | Module missing. |
| 28-31 | 4 | `XX XX XX XX`<br>*big endian* | Missing-SN | Serial number of the radio module that is missing - same notation as `Org-SN`. |

</div>

!!! example "Captured report"
    ```
    02 AB 01 03 FF FF FF FF 03 83 A7 C9 0B 03 83 A7 C9 0B A3 1A D9 0B 0F A8 24 00 33 02 83 A7 BC 5F
    ```
    Module `0x83A7C90B` reports module `0x83A7BC5F` as missing, flags `0x24`. Capture by danielrdt.

##### What Genius Gateway does with it

- The detector with the reporting module gets an entry in its [activity log](../features/device-management.md#viewing-the-activity-log).
  Repeated reports of the same module (every 4 h) are counted on that one entry (count and time of the last report).
- The detector with the missing module - if it is registered - gets the status **Reported missing**. It counts as a
  fault, like the radio link fault that the reporting detector announces later.
- As a line does not report a recovery, the state ends when any packet that the missing module originated or
  transmitted is received again - in practice after the new commissioning -, when a [Present](#present) names the
  module, or when the status is reset by hand.

#### Roll Call {#roll-call}

A module asks the other modules of its line to send their series. It is part of a supervision round, which runs after
a member was missed and after a commissioning.

##### Observations

- Captured after a commissioning and after a module failure, 60 s after a `0x22/0x00`. Forwarded.
- Sent in a supervision round 59 s after the line clock `0x22/0x00`. A module that receives it drops a round
  of its own that was pending and sends its own series for 910 s (6 - 8 bursts) - so that every member gets heard
  before the sender checks again.

##### Basic properties

- Overall packet length: **28 bytes**
- Repetitions: **26**
- Forwarded within network: **yes**, within the own line (forward class 1)

##### Compact view (complete)

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |
Value (hex) | 02 | XX XX | 00 | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | XX XX XX XX |  XX  | XX | 04 | 00 | 33 | 01 |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |    |Flags|   |Fam.|Type|
```

##### Detailed explanation (delta)

<div class="pckt-table" markdown>

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-25* | *26* | | | *See [Base Packet Structure](#base-packet-structure) for details on the common packet part.* `Org-SN` is the module that calls. |
| 24 | 1 | `0x04` | Flags | Type bits 0, forward class 1 - forwarded within the own line only. |
| 26 | 1 | `0x33` | Family | Radio link supervision - see [Message Type Byte](#message-type-byte). |
| 27 | 1 | `0x01` | Type | Roll call. |

</div>

#### Present {#present}

The answer to a [Module Missing](#module-missing) report: a module that hears the reported module names it. It
has not been captured yet, which needs a line with at least three modules.

##### What the modules do

- A module sends it when it receives a Module Missing report about a member whose series it has heard directly in the
  current round. It carries that member's serial number. It goes out once, 0 - 15 s (random) after the report.
- A module that receives it and does not hear the named module itself stops supervising it: the module is there, only
  out of this module's range. It reports the module no more, and learns it again once it hears its series directly.
  Modules that were about to answer the same report drop their own answer.

##### What Genius Gateway does with it

- The *Reported missing* status of the named module's detector ends.
- The activity log gets an entry naming the module that hears it.

##### Basic properties

- Overall packet length: **32 bytes**
- Repetitions: not observed; built like [Module Missing](#module-missing), so presumably the same 26
- Forwarded within network: **yes**, within the own line (forward class 1)

##### Compact view (complete)

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |    28-31    |
Value (hex) | 02 | XX XX | 00 | FF | FF | FF | FF | 00 | XX XX XX XX | 00 | XX XX XX XX | XX XX XX XX |  XX  | XX | 24 | 00 | 33 | 03 | XX XX XX XX |
Field            | Rem-TX |                             |   Org-SN    |    |   Fwd-SN    |   Line-ID   | Hops |    |Flags|   |Fam.|Type| Present-SN  |
```

##### Detailed explanation (delta)

<div class="pckt-table" markdown>

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-25* | *26* | | | *See [Base Packet Structure](#base-packet-structure) for details on the common packet part.* `Org-SN` is the module that answers. |
| 24 | 1 | `0x24` | Flags | Forward class 1 - forwarded within the own line only. |
| 26 | 1 | `0x33` | Family | Radio link supervision - see [Message Type Byte](#message-type-byte). |
| 27 | 1 | `0x03` | Type | Present. |
| 28-31 | 4 | `XX XX XX XX` | Present-SN | Serial number of the module that is present - copied from its `Org-SN`, same notation as in [Module Missing](#module-missing). |

</div>

#### Other telegrams on supervised lines

Three more telegrams accompany the supervision round (the fourth captured one, `0x33/0x01`, is the
[Roll Call](#roll-call)). Genius Gateway names `0x22/0x00` *Line Clock* in the
packet visualizer; the family `0x11` is still shown as *Unknown*. It takes them as a sign of life of the sending
module.

<div class="pckt-table" markdown>

| Family / Type | Length | Flags | Repetitions | Seen | Function |
|:-------------:|:------:|:-----:|:-----------:|:-----|:---------|
| `0x11` / `0x00` | 30 B | `0x48` | about 350 | Long burst after a commissioning and on a module failure; the two payload bytes were always `B6 08`. Forwarded. | Opens a supervision round. `B6 08` is a constant; its meaning is open. |
| `0x11` / `0x01` | 28 B | `0x28` | 11 | Twice, 2 s before the radio link fault. | Sent after the last Module Missing of a round's report phase. |
| `0x22` / `0x00` | 33 B | `0x08` | 23 | About 90 s after every `0x11/0x00`. Payload: hour, minute and second of the line's own clock and a 16-bit day counter. Forwarded. | Sent 89 s after `0x11/0x00`: distributes the line's own clock (3 clock bytes + 16-bit day counter after `22 00`). Receivers presumably set their clock by it. |

</div>

The family `0x11` is not specific to the FM Pro X: FM Basis X modules can send both of its telegrams as well
(`0x11/0x00` with a 16-bit value, `0x11/0x01` without payload). What family `0x11` means beyond the supervision round
is open.

#### Mount Event (old FM Pro) {#mount-event}

An old FM Pro tells that its smoke detector was taken off its base and that it was put back. The telegram shares the
family `0x33` with the radio link supervision but has nothing to do with it.

##### Observations

- Seen in two captures of an old FM Pro on a line set to A.1: once around a network test started on the detector,
  once when the detector was only taken off its base and put back after 18 s, without pressing a button.
- **Taken off its base** (`0x01`): flags `0x41`, a long burst - about 360 copies within 3 s of a burst of about
  6 s (`Rem-TX` `0x18CC` = 6348 ms).
- **Put back** (`0x00`): flags `0x20`, a short burst of about 25 copies (`Rem-TX` 427 ms).
- Not forwarded: every copy came straight from the old FM Pro (`Hops` `0F`), although the line had eleven more
  modules.
- An old FM Basis on the same line was not seen sending it, and neither were FM Basis X or FM Pro X modules.
- Taking the detector off for 18 s sent no [status change](#status-change) with the Dismount flag `0x0020`.

##### What is known and what is open

- According to the manufacturer, dismount detection (*Demontageerkennung*) is a function of the old FM Pro only: an
  FM Pro X signals a dismounting only when an old FM Pro on the line triggers it, and then the detectors flash every
  8 s and beep twice every 48 s[^3]. Since the mount event is not forwarded, that signal presumably travels as the
  Dismount flag `0x0020` of a status change, which is forwarded. Such a status change has not been captured yet.
- When an old FM Pro raises the Dismount flag - after how long off its base, whether a DIP switch decides - and what
  clears it again is open. The mount event is not the flag: putting the detector back sends `0x00`, which says nothing
  about the flag.
- A third value, `0x02` (*removed*), is known but has not been seen on air. What it stands for beyond its name is
  open; a longer time off the base is a guess.

##### What Genius Gateway does with it

- The detector of the sending radio module gets an entry in its activity log: *Taken off its base*, *Put back on its
  base* or *Removed*. The copies of one event are one entry.
- The status flags are left alone: the *Dismounted* status follows the status changes only.
- The packet visualizer names the three telegrams *Taken Off Base*, *Put Back on Base* and *Detector Removed*. The
  telegram names the module's line, so the alarm line of the detector is learned from it as from other frames.

##### Basic properties

- Overall packet length: **29 bytes**
- Repetitions: about **360** (taken off its base), about **25** (put back)
- Forwarded within network: **no**

##### Compact view (complete)

```
Byte offset |  0 |  1-2  |  3 |  4 |  5 |  6 |  7 |  8 |    9-12     | 13 |    14-17    |    18-21    |  22  | 23 | 24 | 25 | 26 | 27 |  28   |
Value (hex) | 02 | XX XX | XX | FF | FF | FF | FF | XX | XX XX XX XX | XX | XX XX XX XX | XX XX XX XX |  0F  | XX | XX | 00 | 33 | 04 |  XX   |
Field            | Rem-TX |Line|                       |   Org-SN    |Line|   Fwd-SN    |   Line-ID   | Hops |    |Flags|   |Fam.|Type| Event |
```

##### Detailed explanation (delta)

<div class="pckt-table" markdown>

| Offset | Length<br>(bytes) | Value | Field | Purpose/Description |
|:------:|:-----------------:|:-----:|:------|:--------------------|
| *0-25* | *26* | | | *See [Base Packet Structure](#base-packet-structure) for details on the common packet part.* `Org-SN` and `Fwd-SN` are the old FM Pro, the line codes its rotary position. |
| 24 | 1 | `0x41` / `0x20` | Flags | `0x41` when taken off its base (type bits 2, flag01 1), `0x20` when put back (type bits 1). Forward class 0 in both. |
| 26 | 1 | `0x33` | Family | See [Message Type Byte](#message-type-byte). |
| 27 | 1 | `0x04` | Type | Mount event. |
| 28 | 1 | `XX` | Event | `0x00`: put back on its base (mounted)<br>`0x01`: taken off its base (dismounted)<br>`0x02`: removed - not seen on air |

</div>

!!! example "Taken off its base and put back"
    ```
    02 CC 18 01 FF FF FF FF 01 ss ss ss ss 01 ss ss ss ss 56 08 E5 E6 0F 42 41 00 33 04 01
    02 AB 01 01 FF FF FF FF 01 ss ss ss ss 01 ss ss ss ss 56 08 E5 E6 0F 43 20 00 33 04 00
    ```
    An old FM Pro on line `0x5608E5E6`, line code `01` (A.1), sequence numbers `42` and `43`; the serial number of the
    module (`ss`) is left out. Capture by aoswald82.

## Line Addressing: Line Code and Line-ID {#line-addressing-fm-basis-x-vs-old-fm-basis}

A radio module belongs to its line by **two** values, and a packet has to match both of them:

| | Line code | Line-ID |
|---|---|---|
| Size | 1 byte | 32 bit |
| Comes from | the two rotary switches of the module (FM Pro X, old FM Basis / FM Pro); fixed to A.0 on an FM Basis X | the radio commissioning - generated there, effectively random, stored by every module of the line |
| In a packet | offset 3 (addressed line), 8 (originator), 13 (forwarder) | offset 18–21 |
| Purpose | separates the lines within one installation and is the basis of the collective alarm | separates installations: neighbouring systems use the same rotary positions, but not the same ID |

This is what the manufacturer describes: after commissioning, a module only reacts to packets carrying *both* the same
line and the same identification code; neighbouring systems are ignored.[^3]

!!! info "Corrected in v1.6.0"
    Up to v1.5.0 this page called the rotary position ("group/line") display metadata that the modules never compare,
    listed the bytes 3, 8 and 13 as an address mode and two unknown constants, and assumed that old FM Basis / FM Pro
    modules have no commissioned ID. All of that was wrong: the rotary position is transmitted in every packet and is
    part of the receive and forward filter, and old modules are commissioned by radio as well.

### Line code

`line code = letter << 4 | number`: the high nibble is the first rotary switch (`0` = A … `7` = H), the low nibble
the second one (`0`–`9`).

| Rotary position | Line code |
|:--:|:--:|
| A.0 | `0x00` |
| A.3 | `0x03` |
| C.3 | `0x23` |
| H.7 | `0x77` |
| every line (`Dst-Line` only) | `0xFF` |

Seen in captures: `0x00` in all packets of FM Basis X modules, `0x03` at the offsets 3, 8 and 13 in the packets of
two FM Pro X modules (see the examples under [Radio Link Supervision](#radio-link-supervision)), and `0x01` at the
offsets 3, 8 and 13 in all packets of a line of old FM Basis, old FM Pro and FM Pro X modules set to A.1 - in the
copies the modules forwarded as well ([#33](https://github.com/hmbacher/genius-gateway/issues/33), see
[Tests on old modules](#tests-on-old-modules)). The same byte appears
in the [acoustic readout](acoustic-readout.md) (byte 29). Offset 30 of the [ConfigCheckProbe response](#configcheckprobe)
is not the line code, as this page said up to v1.7.0: FM Basis X modules send `0x28` or `0x29` there.

### Receiving

A module accepts a packet when all three conditions hold:

1. `Dst-SN` (offset 4–7) is its own serial number or `FF FF FF FF`,
2. `Dst-Line` (offset 3) is its own line code or `0xFF`,
3. `Line-ID` (offset 18–21) is its own Line-ID or `FF FF FF FF` - or the module has no Line-ID yet (`0`).

A packet that fails one of them is only accepted as a [collective alarm](#collective-alarm-lines).

Observed on a line of eleven FM Basis X modules (line code `0x00`): a line test start addressed to its `Line-ID`
made all detectors signal and was forwarded by the modules. The same packet with the line code `0x01` (A.1) at the
offsets 3, 8 and 13 - flags and everything else unchanged - left every detector silent, and no module forwarded it.
The following stop with the line code `0x00` was forwarded by all of them.

### Forwarding

A module forwards a packet of its own line: `Org-Line` (offset 8) equals its own line code and condition 3 above
holds. On forwarding it writes its own line code and serial number into `Fwd-Line` and `Fwd-SN`. Forward class and
hop limit apply as described under [Forwarding](#forwarding-repeater-function); a packet of another line is only
forwarded as a [collective alarm](#collective-alarm-lines).

### Collective alarm lines

The letter **H** stands for the collective alarm lines (*Sammelalarm*; FM Pro and FM Pro X only). A module with DIP
switch 4 (*Receive Collective Alarm*) switched on also accepts and forwards packets of **other** lines, if the packet
carries the collective bit (bit 4 of `Flags`, offset 24) and the two line codes are paired:

| Collective line | Paired with |
|:--:|:--|
| H.0 | A, B |
| H.1 | C, D |
| H.2 | E, F |
| H.4 | A, B, C |
| H.5 | D, E, F |
| H.7 | A – G and H.0, H.1, H.2, H.4, H.5 |

- The pairing works in both directions: a module on a line A.x accepts collective packets from H.0, H.4 and H.7.
- For the lines A – G only the letter counts here, not the number.
- H.3, H.6, H.8 and H.9 are paired with nothing.
- The `Line-ID` is not compared for a collective packet.

The collective bit was seen on air in the [test packets](#tests-on-old-modules) of an old FM Pro with DIP switch 3
(*Send Collective Alarm*) on - start and stop of a network test, flags `0x58` - while an old FM Basis, which has no DIP
switches, sent `0x48` for the same test ([#33](https://github.com/hmbacher/genius-gateway/issues/33)). So the
switch acts on the network test as well, not only on alarms. A line test is sent without the bit whatever the
switch says; that was not captured on a module with DIP 3 on. Whether a collective packet really crosses to another
line, and the pairing above, were not verified on air.

### FM Basis X

- No rotary switches: the line code is permanently `0x00` (A.0). No DIP switches either, so no collective alarm.
- It follows that FM Basis X modules only work together with modules whose rotary switches are set to A.0 - the
  manufacturer's rule for mixed operation with old modules.[^3] The rule comes from the fixed line code, not from the
  generations: old FM Basis / FM Pro and FM Pro X modules work together on other positions as well - observed on a
  line set to A.1 ([#33](https://github.com/hmbacher/genius-gateway/issues/33)).
- Over smartsonic [acoustic readout](acoustic-readout.md), bytes 25–28 carry the commissioned 32-bit `lineId`
  (non-zero once commissioned; `0` = unassigned) and byte 29 the line code.

### Old generation - FM Basis and FM Pro

- Two rotary switches (letter `A–G`/`H`, number `0–9`; the manufacturer speaks of up to 70 lines). Factory default
  is A.0.
- The modules are **commissioned by radio as well**, and the commissioning gives them a 32-bit `Line-ID`. Reported for
  an installation with old FM Pro and FM Basis modules ([#33](https://github.com/hmbacher/genius-gateway/issues/33)):
    - A module that is inserted with its rotary switches set like those of the others (A.1) does **not** join their line by that alone. Its `Line-ID` stays `0` ("not set") until it is commissioned.
    - A commissioning started on a detector that already belongs to the line takes new modules into that line: they adopt its `Line-ID` - the procedure of the manufacturer's manual. A commissioning started on a new detector opens a **new line with a new `Line-ID`** - with the rotary switches unchanged.
    - So the rotary position alone does not make a line. As on the X generation, both values count.
    - Old FM Basis, old FM Pro and FM Pro X modules can be commissioned into one line and share its `Line-ID`.
- Old modules carry their line code at the offsets 3, 8 and 13 like the X generation: `0x01` in every packet of a line set to A.1, also in the copies they forward ([#33](https://github.com/hmbacher/genius-gateway/issues/33)).
- Over smartsonic, an old module transmits **only its type and serial number** - *not* the radio dataset. The acoustic `lineId` (bytes 25–28) reads **`0`**. The `Line-ID` and the line code of an old module are therefore only visible **on air**, in the packets it sends.
- An old FM Pro sends a [mount event](#mount-event) (`0x33/0x04`) when its detector is taken off its base and when it is put back. An old FM Basis was not seen sending it; dismount detection is a function of the old FM Pro only[^3].
- Line test and network test are started on a detector taken off its base - the test button starts the line test, the button of the radio module the network test, see [Tests on old modules](#tests-on-old-modules).

### Observed Line-IDs

| Radio module | Rotary position | `Line-ID` (hex) | `Line-ID` (dec) |
|---|:---:|:---:|:---:|
| old FM Basis | A.0 | `0xD7F75240` | 3623309888 |
| old FM Basis, old FM Pro and FM Pro X on one line (see #33) | A.1 | `0x5608E5E6` | 1443423718 |
| FM Basis X | A.0 (fixed) | `0xA9B22DF3` | 2847026675 |

### What the gateway makes of it

- **Receiving.** The gateway listens to every packet, whatever its line code and `Line-ID`. It keys alarm lines on
  the `Line-ID`. The line code of the originator (`Org-Line`) gives the line setting of a detector with any radio
  module but the *FM Basis X* (fixed to A.0) - the old FM Basis / FM Pro included, also over a rotary position entered
  by hand that does not match -, and of an alarm line that is added from the packet or whose detectors do not tell
  it - never from a packet originated by a gateway. The [packet visualizer](../features/packet-visualizer.md)
  shows all three line codes.
- **Alarm line of a detector.** It is **taken over from the radio packets of its module**: an alarm, a status change,
  a line test or a telegram of the radio link supervision names the `Line-ID` and the line code. For old modules that
  is the only source, see [Device Management](../features/device-management.md#detectors-with-an-old-radio-module).
  Until their first packet their rotary position can be entered by hand.
- **Transmitting.** Line test, fire alarm and commissioning packets of the gateway carry the
  [line setting](../features/alarm-lines-management.md#line-setting) of the alarm line at the offsets 3, 8 and 13.
  Up to v1.5.0 it was always `0x00` (A.0), and by the receive rule above modules set to another rotary position did
  not accept them - observed with the line code the other way round: a line test start with the line code `0x01`
  was ignored by a line set to A.0 (see [Receiving](#receiving)). It fits the report in #33 that a commissioning
  started by the gateway had no effect on a line set to A.1 - confirmed by the reporter. With the line setting A.1 the
  line test of the gateway reached that line: all twelve modules, old and X, forwarded start and stop
  ([#33](https://github.com/hmbacher/genius-gateway/issues/33)). The range test is not affected: its [ConfigCheckProbe](#configcheckprobe) addresses every line.
- Old modules were observed **not** to answer the [ConfigCheckProbe](#configcheckprobe) of the range test.

[^1]: See [Packet Fragmentation](#packet-fragmentation) section for details on the 64-byte total packet size limit that constrains the maximum payload to 59 bytes in practice.
[^2]: Genius Gateway uses FF FF FF FE (4294967294) as serial number when it sends packets. See [Alarm Lines Management](../features/alarm-lines-management.md) for more information.
[^3]: Source: Hekatron *Bedienungsanleitung Funkmodul Basis X / Pro X* (7003145), section "Identifikationscode", and *Genius Funksysteme im Mischbetrieb* whitepaper (7050644).
 