---
icon: tabler/chart-dots-3
---

# Radio Survey

The Radio Survey page shows the radio links of your installation: how well the gateway hears each smoke detector, and which smoke detectors hear each other. It answers the questions that come up when a smoke detector is added, moved or reported as out of range - is the gateway placed well, does every smoke detector have more than one neighbour, and which smoke detector must not fail.

![Radio Survey](../assets/images/software/gg-radio-survey.png)

!!! info "Access Requirements"
    The Radio Survey is only accessible to users with administrator privileges.

## Where the Data Comes From

The gateway only listens. It keeps two things it hears:

| Source | What it tells | Audible |
|--------|---------------|---------|
| :tabler-radar: **Signal Probe** | How well the gateway hears each smoke detector in its range | No |
| :tabler-location: **Line test** | Which smoke detectors of the alarm line hear each other, and how well the gateway hears them | Yes - the smoke detectors signal the test |

After the start of a line test every radio module of the line asks which modules hear it, and every module in range answers each of these questions. The gateway hears the answers of the modules in its own range and learns from each one that the answering module hears the asking one. A link is therefore only known when the gateway hears the module that reports it - what a smoke detector out of the gateway's range hears stays unknown, while other smoke detectors may still report that they hear it.

The same exchange takes place during the commissioning of an alarm line and during a line or network test started at a smoke detector. The gateway keeps what it hears then, too.

!!! note "Old FM Basis / FM Pro modules"
    These modules do not answer a Signal Probe. How well the gateway hears them shows after a line test.

## Running a Survey

### :tabler-radar: Signal Probe

Click :tabler-radar: **Start a Signal Probe**. The survey is silent and takes about a minute; the map shows the new signal strengths when it is done. It is the same survey as on the [Device Management](device-management.md#signal-probe-discovery) page - new smoke detectors are registered there.

### :tabler-location: Line Test

1. Choose the alarm line under **Alarm line** (with a single alarm line there is nothing to choose)
2. Click :tabler-location: **Start a line test** and confirm
3. The gateway starts the line test, listens for 90 seconds and ends the test. A banner shows the time left and what was heard so far; the map fills in meanwhile
4. **End now** ends the test early and keeps what was heard

![Line Test of the Radio Survey](../assets/images/software/gg-radio-survey-line-test.png)

!!! warning "The smoke detectors signal the test"
    During a line test the smoke detectors of the line signal audibly, as with [Start Line Test](alarm-lines-management.md#start-line-test) on the Alarm Lines page. The test is sent for the [line setting](alarm-lines-management.md#line-setting) of the alarm line; smoke detectors set to another line do not take part, and the confirmation names them.

A line test cannot be started while a smoke detector is alarming, while a Signal Probe runs or while the radio is switched off. If the gateway cannot end the test - the radio was switched off meanwhile, for example - it says so; the smoke detectors end it by themselves after about 15 minutes, and [Stop Line Test](alarm-lines-management.md#stop-line-test) ends it earlier.

Below the controls the page names the last line test of the chosen alarm line, and the alarm lines that had none yet.

## The Map

The gateway is in the centre. In the first arrangement the smoke detectors it hears form a ring around it. A smoke detector the gateway does not hear follows in the next ring, beside the smoke detector of its alarm line that passes its alarm on - the rings show how many steps an alarm takes to the gateway. Smoke detectors without a way to the gateway come last.

| Sign | Meaning |
|------|---------|
| Coloured line to the gateway | The gateway hears the smoke detector: green - well (-70 dBm or better), amber - fair (-70 to -80 dBm), red - weak (below -80 dBm). The value is written on the line |
| Grey line | Two smoke detectors hear each other |
| Dashed grey line with an arrow | Heard in this direction only: the smoke detector at the start of the arrow is heard by the one at its tip |
| Pale line | Old: not seen for 30 days |
| Blue symbol | Registered smoke detector |
| Grey symbol | Unknown smoke detector: a radio module in range that is not registered - of a neighbouring installation, for example |
| Red ring, flame | Smoke detector in alarm |
| Red ring, exclamation mark | Smoke detector with a fault (battery, smoke chamber, radio link...) |
| Amber ring, warning triangle | [Weak spot](#weak-spots) |

Move the pointer over a smoke detector or a line for its details. Click a smoke detector to select it: the rest of the map is dimmed, and the panel beside the map lists the smoke detectors it hears and is heard by, with the age of each link.

![A Selected Smoke Detector](../assets/images/software/gg-radio-survey-selected.png)

### Arranging the Map

Drag a smoke detector to where it belongs - by floor or by room, for example. The arrangement is stored in the gateway, so it is the same in every browser.

- **Lock the arrangement** - nothing can be dragged by mistake
- :tabler-arrows-maximize: **Fit** - show the whole map
- :tabler-restore: **Back to the rings** - discard the places set by hand
- Mouse wheel or pinch to zoom, drag the background to move the map

### What Is Shown

- **Alarm line** - one alarm line or all of them
- **Unknown smoke detectors** - also show the radio modules that are not registered. Select one and click **Remove from the survey** to forget it; it comes back when it is heard again
- **Links between smoke detectors** - hide them to see the links of the gateway alone
- **Old links** - links not seen for 30 days
- **Weak spots** - mark them

## Weak Spots { #weak-spots }

An alarm is passed on from smoke detector to smoke detector within its alarm line, and the gateway has to hear at least one of the smoke detectors that pass it on. A smoke detector is marked as a weak spot when

- other smoke detectors of the line lose the link to the rest of the line if it fails - the details of the selected smoke detector name them, or
- it has no link to another smoke detector of its alarm line, or
- the gateway hears neither the smoke detector itself nor one that passes its alarm on

A weak spot is not a fault: as long as every smoke detector works, so does the line. It tells where a second path is missing - a smoke detector placed in between, or a better place for the gateway, removes it.

Only links seen in both directions within the last 30 days count, and only alarm lines that were surveyed by a line test are judged: without one the gateway does not know which smoke detectors hear each other.

## The Matrix

**View > Matrix** shows the same data as a table: a row reads "this smoke detector hears the smoke detectors of the filled columns". The first column is the gateway with the signal strength. A framed light field is a link heard in this direction only, a pale field an old one.

![Matrix of the Radio Survey](../assets/images/software/gg-radio-survey-matrix.png)

## Clearing the Survey

:tabler-trash: **Clear the radio survey** forgets which smoke detectors hear each other and how well the gateway hears them. The arrangement of the map stays.

The survey holds up to 128 radio modules and 2048 links between them. The page says so when it is full; clear the survey or remove unknown smoke detectors then.

## Related Documentation

- [Device Management](device-management.md#signal-probe-discovery) - Signal Probe and the signal strength of each smoke detector
- [Alarm Lines Management](alarm-lines-management.md#alarm-line-actions) - Line test and the other actions of an alarm line
- [HTTP API](../api/http-api.md#radio-survey) - The survey as JSON
- [Protocol Analysis](../reverse-engineering/protocol-analysis.md#commissioningprobe-request) - The packets the survey is built from
