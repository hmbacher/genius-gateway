---
icon: tabler/chart-dots-3
---

# Radio Survey

The Radio Survey page shows the radio links of your installation: how well the gateway hears each smoke detector, and which smoke detectors hear each other. It answers the questions that come up when a smoke detector is added, moved or reported as out of range - is the gateway placed well, does every smoke detector have more than one neighbour, and which smoke detector must not fail.

![Radio Survey](../assets/images/software/gg-radio-survey.png)

!!! info "Access Requirements"
    The Radio Survey is only accessible to users with administrator privileges.

## Where the Data Comes From

The gateway only listens. It keeps what it hears from four sources - two that you start, two that come by themselves:

| Source | What it tells | Audible |
|--------|---------------|---------|
| :tabler-radar: **Signal Probe** | How well the gateway hears each smoke detector in its range, and how well the smoke detector hears the gateway | No |
| :tabler-location: **Line test** | Which smoke detectors of the alarm line hear each other, and how well the gateway hears them | Yes - the smoke detectors signal the test |
| **Packets that are passed on** | A smoke detector that passes a packet on which it received from the sender itself hears that sender | No - everyday radio traffic |
| **Radio link supervision** (FM Pro X) | Which smoke detector another one misses, and which one still hears it; how well the gateway hears the daily sign of life of each smoke detector | No |

After the start of a line test every radio module of the line asks which modules hear it, and every module in range answers each of these questions. The gateway hears the answers of the modules in its own range and learns from each one that the answering module hears the asking one. A link is therefore only known when the gateway hears the module that reports it - what a smoke detector out of the gateway's range hears stays unknown, while other smoke detectors may still report that they hear it.

The same exchange takes place during the commissioning of an alarm line and during a line or network test started at a smoke detector. The gateway keeps what it hears then, too.

A line test asks every smoke detector of the line, so only a line test gives the whole picture. The other two sources add to it over time, one pair of smoke detectors at a time:

- **Packets that are passed on.** Every status change, alarm or test a smoke detector sends is passed on by the smoke detectors of its line. The ones that received it from the sender itself say so in the packet, and the gateway takes from each of them that it hears the sender.
- **Radio link supervision.** FM Pro X modules with [radio link supervision](device-management.md#radio-link-supervision) switched on check each other once a day. A smoke detector that misses another one reports it, and the link between the two is shown as [reported missing](#reported-missing). A smoke detector that still hears the missing one says so as well, which is a link like any other.

A line test shows the links that came through; another line test can add more. A link stays in the survey once it was heard - a survey does not have to be repeated to keep it. The tooltip of a link on the map tells when it was last heard.

!!! note "Old FM Basis / FM Pro modules"
    These modules do not answer a Signal Probe. How well the gateway hears them shows after a line test.

## Finding Smoke Detectors { #finding-smoke-detectors }

:tabler-radar: **Find smoke detectors** runs a survey from the first step to the last. It also finds the smoke detectors and alarm lines that are not registered yet - the button of the same name on the [Smoke Detectors](device-management.md#finding-smoke-detectors) page leads here.

It works in two stages:

1. **Signal Probe** - silent, about a minute. Every radio module in direct range of the gateway answers, with its alarm line and how well it heard the gateway
2. **Line tests** - audible, one per chosen alarm line, about one and a half minutes each. The gateway starts the test, listens and ends it

![Starting the Discovery](../assets/images/software/gg-radio-survey-discovery-start.png)

Between the two, the choice of the alarm lines opens by itself, see [below](#choosing-the-alarm-lines). At the end the result opens by itself, see [below](#the-result).

A bar above the map shows the step, the time left and what was heard so far; the map fills in meanwhile. :tabler-x: **End** stops the discovery at any step: a line test that runs is ended, and what was heard is kept.

![The Discovery During a Line Test](../assets/images/software/gg-radio-survey-discovery.png)

!!! warning "The smoke detectors signal the test"
    During a line test the smoke detectors of the line signal audibly, as with [Start Line Test](alarm-lines-management.md#start-line-test) on the Alarm Lines page. The test is sent for the [line setting](alarm-lines-management.md#line-setting) of the alarm line; smoke detectors set to another line do not take part.

The discovery cannot be started while a smoke detector is alarming or while the radio is switched off; the start dialog says so.

### Choosing the Alarm Lines { #choosing-the-alarm-lines }

The dialog lists the alarm lines of the gateway and those that only the Signal Probe found, each with the number of radio modules that answered and the strongest signal. The alarm lines of the gateway are chosen. The others carry the badge *not registered* and cannot be chosen: the gateway tests its own alarm lines only - a line test makes every smoke detector of a line signal it, and these lines may be your neighbours'. An alarm line of yours among them is [adopted](alarm-lines-management.md#adopting-an-alarm-line) from the result and tested with the next discovery.

![Choosing the Alarm Lines](../assets/images/software/gg-radio-survey-discovery-choice.png)

**Start line tests** goes on, **Skip line tests** keeps the Signal Probe alone. Without a choice within ten minutes the discovery ends after the Signal Probe.

!!! tip "A new installation"
    When no alarm line is registered yet, every alarm line the Signal Probe finds is a new one - yours and your neighbours' look the same, and none can be tested. The result lists them with **Adopt**: adopt yours - you start a line test at one of its smoke detectors -, then run the discovery again for its line test. To know which of the lines is yours, read out one of your smoke detectors [acoustically](device-management.md#adding-via-acoustic-readout) first: it names its alarm line, and the start dialog recommends it.

### The Result { #the-result }

For each tested alarm line the result shows

- how many smoke detectors of the line took part, and how many radio modules of other installations answered them
- *Not heard* - registered smoke detectors of the line that did not take part, after a line test that ran its full time
- the number of weak spots
- the radio modules of the line that belong to no registered smoke detector

![Result of the Discovery](../assets/images/software/gg-radio-survey-discovery-result.png)

A radio module belongs to the tested line when it asks who hears it during the test, or when its question is answered. A module that only answers belongs to another installation: it hears the line, but does not take part in its test.

What is not registered can be added right away:

- :tabler-circle-plus: **Add** opens the smoke detector editor with the serial number of the radio module filled in; the serial number of the smoke detector is on its label
- :tabler-circle-plus: **Add all** opens the editors one after the other; closing an editor without saving stops there

Below the tested lines the result names the **alarm lines that are not registered** whose radio modules answered the Signal Probe, each with :tabler-home-plus: **Adopt**. It opens the [adoption](alarm-lines-management.md#adopting-an-alarm-line) of the line: start a line test or network test at one of its smoke detectors, and the line is one of the gateway.

**Test again** repeats the line tests of the same alarm lines, without a Signal Probe. Until the result is put away with :tabler-x:, **Show result** in the bar opens it again - after a restart of the gateway as well.

The details of a smoke detector on the map offer the same with the buttons at their top: :tabler-circle-plus: **Add detector** for an unknown one, :tabler-home-plus: **Adopt alarm line** when its alarm line is not registered. For a registered one :tabler-pencil: **Edit detector** opens its editor.

### Alarm and Open Line Tests

An alarm stops the discovery. The line test that runs cannot be ended during the alarm; the bar says so, and the gateway ends the test once the alarm is over, if the smoke detectors are still in it.

If the gateway could not end a line test - it restarted during the test, or its radio was switched off - the bar and the result say so and offer **End the test now**. Otherwise the smoke detectors end it by themselves after about 15 minutes; [Stop Line Test](alarm-lines-management.md#stop-line-test) ends it as well.

Above the map the page names the alarm lines that had no line test yet.

## The Map

The gateway is in the centre. In the first arrangement the smoke detectors it hears form a ring around it. A smoke detector the gateway does not hear follows in the next ring, beside the smoke detector of its alarm line that passes its alarm on - the rings show how many steps an alarm takes to the gateway. Smoke detectors without a way to the gateway come last.

### Alarm Line Colours { #alarm-line-colours }

Symbol and ring of a smoke detector carry the colour of its **alarm line**. What belongs together is seen at a glance - also for the radio modules of other installations in range, and wherever the smoke detectors were dragged to. A smoke detector whose alarm line is not known is drawn in grey.

Directly below the drawing, in the frame of the map and of the matrix, the page lists the alarm lines of the survey - each a button with a dot in its colour, its name and its number of smoke detectors:

- **Solid outline** - a registered line of the gateway. They come first, in the order of the [Alarm Lines](alarm-lines-management.md) page. :tabler-pencil: at a line opens its [edit dialog](alarm-lines-management.md#editing-an-alarm-line), where its name and its [colour](alarm-lines-management.md#colour) are set
- **Dashed outline** - an alarm line the gateway heard that is not its own, named `Line`, its ID and its line setting. The line with the most smoke detectors comes first. :tabler-home-plus: at a line adopts it - it becomes a line of the gateway, see [Adopting an Alarm Line](alarm-lines-management.md#adopting-an-alarm-line)

The buttons choose what is shown. With none chosen the page shows every alarm line. A click on a line shows that line alone; every further line you click joins it, a second click takes a line out again. A chosen line has a light ground. :tabler-filter-off: **Show all** ends the choice. The lines that are not registered are listed while **Unknown detectors** is switched on.

Whether a smoke detector itself is registered is told by its ring: **solid** for a registered detector, **dashed** for an unknown one - a radio module in range that is not registered, of a neighbouring installation, for example, or one of your own that still has to be added.

### Signs { #signs }

The legend below the map names the signs that are on it:

| Sign | Meaning |
|------|---------|
| Coloured line to the gateway | The gateway hears the smoke detector: green - well (-70 dBm or better), amber - fair (-70 to -80 dBm), red - weak (below -80 dBm). The value is written on the line. When the smoke detector told in a Signal Probe how well it hears the gateway, colour and value are those of the weaker direction; the tooltip names both |
| Grey line | Radio link between two smoke detectors |
| Dashed red line with a cross | [Reported missing](#reported-missing): one of the two smoke detectors does not hear the other one any more |
| Solid ring | Registered detector, in the colour of its alarm line |
| Dashed ring | Unknown detector: a radio module in range that is not registered - of a neighbouring installation, for example |
| Red ring, flame | Detector in alarm |
| Red ring, exclamation mark | Detector with a fault (battery, smoke chamber, radio link...) |
| Amber ring, warning triangle | [Weak spot](#weak-spots) |

Move the pointer over a smoke detector or a line for its details. Click a smoke detector to select it: the rest of the map is dimmed, and the panel beside the map lists the smoke detectors it has a radio link with. Each list folds away with a click on its title.

![A Selected Smoke Detector](../assets/images/software/gg-radio-survey-selected.png)

### The Buttons on the Map

The buttons above the map choose what it shows. A button in colour is switched on; a tooltip names each one. Separators divide them into the view, the filters and the handling of the map:

| | Button | |
|-|--------|-|
| View | :tabler-chart-dots-3: **Map**, :tabler-table: **Matrix** | See [The Matrix](#the-matrix) |
| Filters | :tabler-circle-dashed: **Unknown detectors** | Show the radio modules that are not registered; the number on the button counts them. Switched on unless you switch it off |
| | :tabler-line: **Radio links** | Hide the links between smoke detectors to see the links of the gateway alone |
| | :tabler-alert-triangle: **Weak spots** | Mark the [weak spots](#weak-spots) |
| Map | :tabler-arrows-maximize: **Fit** | Show the whole map |
| | :tabler-restore: **Back to the rings** | Discard the places set by hand |
| | :tabler-lock: **Lock** | Nothing can be dragged by mistake |

The matrix has the view and the first filter only.

The alarm lines to show are chosen [below the drawing](#alarm-line-colours).

The grip in the middle of the drawing's lower edge changes its height: drag it down for a higher map or matrix, double-click it for the usual height.

The view, the chosen alarm lines, the three filters and the height of the drawing are kept: the page opens the way you left it. They are kept in the browser, for each user of the gateway separately - another browser or device starts with the map, all alarm lines, every filter switched on and the usual height.

To forget an unknown smoke detector, select it and click :tabler-eraser: **Remove from the survey**; it comes back when it is heard again. When the map is empty only because the unknown smoke detectors are hidden, it says so and offers to show them.

### Arranging the Map

Drag a smoke detector to where it belongs - by floor or by room, for example. The arrangement is stored in the gateway, so it is the same in every browser. Zoom with the mouse wheel or by pinching, and drag the background to move the map.

### Reported Missing { #reported-missing }

With radio link supervision a smoke detector that does not receive the daily sign of life of another one reports it as missing. The map shows that report on the link between the two - a dashed red line with a cross - and the details of both smoke detectors name it: *Reported as missing* for the one that sent the report, *Reported missing by* for the other. The smoke detector that is missed shows the fault *Reported missing* as well, as in the [list of smoke detectors](device-management.md#radio-link-supervision).

The report is about the link between these two. The missing smoke detector may still be heard by others, and the map keeps those links.

The mark goes when a packet tells that the smoke detector is heard again by the one that reported it: an answer in a line test, a packet it passed on, or its confirmation in the supervision. After the cause is removed, a line test of the alarm line brings the map up to date.

## Weak Spots { #weak-spots }

An alarm is passed on from smoke detector to smoke detector within its alarm line, and the gateway has to hear at least one of the smoke detectors that pass it on. A smoke detector is marked as a weak spot when

- other smoke detectors of the line lose the link to the rest of the line if it fails - the details of the selected smoke detector name them, or
- it has no link to another smoke detector of its alarm line, or
- the gateway hears neither the smoke detector itself nor one that passes its alarm on, or
- it asked three times or more who hears it in the last line test of the survey

A weak spot is not a fault: as long as every smoke detector works, so does the line. It tells where a second path is missing - a smoke detector placed in between, or a better place for the gateway, removes it.

A link that is reported missing does not count, and only alarm lines that were surveyed by a line test are judged: without one the gateway does not know which smoke detectors hear each other.

### How Often a Smoke Detector Asked

In a line test a smoke detector asks who hears it, and it asks again until it receives an answer. The gateway counts the questions of every smoke detector it hears during a line test of the survey. Once is the normal case. A second question can be chance - all smoke detectors of a line ask at about the same time, and answers get lost. A smoke detector that asked three times or more went without an answer for a long time: the others do not hear it, or it does not hear them. It is marked as a [weak spot](#weak-spots), and its details give the number.

The number is known only for smoke detectors the gateway hears itself, and it is the one of the last line test of a discovery.

## The Matrix

:tabler-table: **Matrix** shows the same data as a table: a filled field is a radio link between the smoke detectors of its row and its column. The first column is the gateway with the signal strength. A red cross: the smoke detector of the row [reported](#reported-missing) the one of the column as missing. The matrix always has every link, and a triangle marks each weak spot: **Radio links** and **Weak spots** of the map do not change it. The dot in front of a row and below a column is the colour of the alarm line of that smoke detector.

![Matrix of the Radio Survey](../assets/images/software/gg-radio-survey-matrix.png)

## Clearing the Survey

:tabler-trash: **Clear the radio survey** forgets which smoke detectors hear each other, which were reported missing and how well the gateway hears them. The arrangement of the map stays, and so do the alarm lines with their colours - the lines that are not registered are a list of their own, on the [Alarm Lines](alarm-lines-management.md#not-registered) page, where each can be forgotten. Use it after smoke detectors were moved or taken out of service: links are not dropped by age.

The survey holds up to 128 radio modules and 2048 links between them. The page says so when it is full; clear the survey or remove unknown smoke detectors then.

## Related Documentation

- [Device Management](device-management.md#finding-smoke-detectors) - Signal Probe and the signal strength of each smoke detector
- [Alarm Lines Management](alarm-lines-management.md#alarm-line-actions) - Line test and the other actions of an alarm line
- [HTTP API](../api/http-api.md#radio-survey) - The survey as JSON
- [Protocol Analysis](../reverse-engineering/protocol-analysis.md#commissioningprobe-request) - The packets the survey is built from
