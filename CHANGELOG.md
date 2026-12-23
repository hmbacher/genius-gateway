# v1.8.0

## Log
The gateway now has a log that can be read and set while it runs - on the new page **System > Log**. Up to v1.7.0 the log went to the serial port only, at the one level the firmware was built with.

- **Log page**: the lines the gateway holds and new ones as they are logged, with a filter by level and by text and a download. Next to the filters: how many errors and warnings are among the lines - a click shows those only. Below the lines: since when the list reaches back. Every signed-in user can read it
- **Log level, set on the running gateway**: Error, Warning, Info (the default), Debug or Verbose - for the application and for the libraries it is built on alike (WiFi, HTTP server, MQTT, TLS). The libraries log up to Debug; Verbose adds every step of the application. Takes effect when saved, without a restart
- **Outputs with a level of their own**: the serial port, the flash memory of the gateway (off by default; 512 KB, the oldest lines make room, still there after a restart or a power cut - the page tells how many errors and warnings the stored log holds), and a syslog server in the network (off by default; UDP, RFC 5424 - what is logged before the WiFi connection is there is sent once it is)
- **What guests read**: users without administrator rights read the log up to a level an administrator sets (Info by default), or not at all
- **The last lines before a crash**: after a crash or a watchdog restart the gateway logs the lines again that it logged right before - they reach the files and the syslog server that way
- **Access tokens are not logged**: at Debug the HTTP server logs the address and the headers of every request; a token in them, the values of the headers and the content of a request nobody read are replaced by `***` before the line is stored
- **No log line holds up the reception**: a line is stored in RAM by the task that logs it and carried on by a task that only runs when nothing else does. Measured with every output switched on: of 300 copies of a frame, sent 10 ms apart, all 300 were received at Info, at Debug and at Verbose
- **Serial port**: the lines look like those of the ESP-IDF - `I (12345) tag: message` - without file name, line number and function. Without a reader connected nothing is printed and nothing waits for the port
- A factory reset deletes the log files

See **[Log](https://hmbacher.github.io/genius-gateway/setup/system/#log)** and, for how it is built, **[Logging](https://hmbacher.github.io/genius-gateway/development/logging/)**.

## Radio Survey
The new page **Gateway > Radio Survey** shows the radio links of the installation: how well the gateway hears each smoke detector, and which smoke detectors hear each other.

- **Map and matrix**: the gateway in the centre, a line to every smoke detector it hears - green, amber or red by signal strength - and a line between two smoke detectors with a radio link. The matrix shows the same as a table. Buttons above the map choose what it shows; the legend names only the signs that are on it. The drawing is made higher or lower by dragging the grip at its lower edge. The view, the chosen alarm lines, the filters and that height are kept in the browser, per user: the page opens the way it was left
- **Where the data comes from**: after the start of a line test every radio module asks which modules hear it, and the modules in range answer. The gateway keeps what it hears of these answers - also when the test was started at a smoke detector - and the signal strengths of a Signal Probe
- **The map grows by itself**: a smoke detector that passes a packet on which it received from the sender itself hears that sender - every status change, alarm or test adds such links, silently. A link stays once it was heard; a survey does not have to be repeated to keep it, and another line test can add links the first one missed
- **Radio link supervision on the map** (FM Pro X): a smoke detector that reports another one as missing is shown with the link between the two - a dashed red line with a cross - until a packet tells that it hears it again; the answer of a smoke detector that still hears the missing one is a link, and the daily sign of life gives the signal strength at the gateway
- **Find smoke detectors**: one button runs the survey from start to end - a silent Signal Probe, the choice of the alarm lines to test, and a line test per chosen line, each started, listened to for 90 seconds and ended by the gateway. A bar above the map shows the step and the time left; the discovery can be ended at any step. The alarm lines of the gateway are chosen; those only the Signal Probe found cannot be chosen - they may be a neighbour's, and the gateway tests its own lines only. The smoke detectors of a tested line signal the test
- **What belongs to a line**: a radio module that asks who hears it during the line test, or whose question is answered, belongs to the tested line; modules that only answer are counted as other installations
- **Adding what was found**: the result names per line the smoke detectors that took part, the registered ones that were not heard and the radio modules of no registered smoke detector. Smoke detectors are added from there - one by one or all, one editor after the other - and from the details of the map; an alarm line that is not registered is adopted from there (see below). The result stays until it is put away, also over a restart of the gateway
- **Alarm and open tests**: an alarm stops the discovery, and the gateway ends the line test once the alarm is over. A line test the gateway could not end - after a restart, for example - is named, with a button to end it
- **Both directions to the gateway**: a radio module tells in its answer to a Signal Probe how well it heard the probe. The map and the matrix show the weaker of the two directions, the details both
- **The Signal Probe moved**: it is no longer started on the Smoke Detectors page. Its button there, now *Find smoke detectors*, opens the Radio Survey page with the discovery
- **Weak spots**: a smoke detector other smoke detectors of its alarm line depend on - without it they lose the link to the rest of the line -, one without a link to its line, and one whose alarm does not reach the gateway are marked, for alarm lines that were surveyed by a line test. So is a smoke detector that asked three times or more who hears it during the line test: a radio module asks again until it gets an answer, and the gateway counts the questions
- **Unknown smoke detectors**: radio modules in range that are not registered - of a neighbouring installation, for example - are shown unless they are switched off, and can be removed. The alarm lines to choose from name their number of smoke detectors, unknown ones included
- **Arrangement**: drag the smoke detectors to where they belong, by floor or room. The places are stored in the gateway and can be locked
- The survey holds up to 128 radio modules and 2048 links and is kept over a restart. Like the page, it is for administrators: it is read with `GET /rest/radio-survey`, the discovery is run with `POST /rest/radio-survey/discovery`, and the event `radio-survey` reports its progress

See **[Radio Survey](https://hmbacher.github.io/genius-gateway/features/radio-survey/)**.

## Alarm Lines: Adopted, Not Just Added
Up to v1.7.0 an alarm line became a line of the gateway by adding it - by hand with its ID, from a file, or by itself from a packet the gateway heard. The gateway then sent line tests, fire alarms and commissioning for it. The ID of an alarm line is in every packet of its smoke detectors: anyone in radio range of a neighbour's smoke detectors could have set off their sirens with a gateway. An alarm line now has to be **adopted**.

- **Adopting**: the gateway waits 5 minutes for the start of a line test or network test that a smoke detector of the line sends, and ends that test by itself. Whoever can start a test at a smoke detector has it in his hands - nothing else counts: not a test another gateway sends, not an acoustic readout, not a file. Closing the dialog ends the adoption
- **Registered and not registered**: only a registered alarm line takes line tests, fire alarms and commissioning, is tested by a discovery and is published to Home Assistant and the MQTT value tree. Every other line is listed, nothing more. In the value tree that holds for a line with smoke detectors of the gateway on it as well: up to v1.7.0 such a line had its `lines/...` topics without being an alarm line of the gateway; the smoke detectors keep their own topics
- **Every alarm line that is heard is listed**: the Alarm Lines page shows them below the lines of the gateway, as *not registered*, with **Adopt** and **Forget**. A line added by hand or imported is listed there as well until it is adopted
- **After the update**: the alarm lines a gateway has when it is updated to v1.8.0 are taken over as registered - nothing has to be adopted again. Look through them once and delete a line that is not yours
- **The three gateway settings *Add alarm line ID of received ... packets automatically* are gone**, and with them their switches in Home Assistant, which the gateway removes there
- **Import and restore**: whether a line is registered is kept in the gateway, not in a file. A line of a file that the gateway does not have registered has to be adopted - after a factory reset or on another gateway that is every line. A file holds the registered alarm lines only, and loading one replaces those: lines that are not registered are neither written nor removed
- **A colour per alarm line**: the Radio Survey draws symbol and ring of a smoke detector in the colour of its alarm line - registered or not -, so that what belongs together is seen at a glance, also among the radio modules of other installations in range and on a map arranged by hand. A solid ring is a registered smoke detector, a dashed one an unknown one. Below the drawing the alarm lines are listed as buttons - the registered ones first, the others with a dashed outline -, with **Edit** and **Adopt**: a click shows the chosen lines only, none chosen shows all; the matrix marks rows and columns
- **Colour picker**: the gateway proposes a colour for every line, the next of 16 that no other line has. The edit dialog of an alarm line sets any other one. A line has the same colour in the light and in the dark design
- `POST /rest/alarm-lines/adopt`, `GET /rest/alarm-lines/adopt`, `POST /rest/alarm-lines/adopt/cancel` and the event `alarm-line-adoption`; the alarm lines carry `registered` (read only) and `color`. `/rest/alarm-lines/do` answers `404` for a line that is not registered, a discovery `409`
- **Going back to v1.7.0 or older**: the older firmware takes every listed alarm line for its own, the ones that were only heard included. See **[Going Back to an Older Firmware](https://hmbacher.github.io/genius-gateway/setup/system/#going-back-to-an-older-firmware)**
- The build option `FT_ALLOW_BROADCAST` and the broadcast alarm line it added are removed

See **[Adopting an Alarm Line](https://hmbacher.github.io/genius-gateway/features/alarm-lines-management/#adopting-an-alarm-line)** and **[Alarm Line Colours](https://hmbacher.github.io/genius-gateway/features/radio-survey/#alarm-line-colours)**.

## Security
- **A new password ends the access tokens of that user**: a token held only the name of the user and the administrator right, so every sign-in returned the same token and it stayed valid whatever happened to the password. A token now ends when the password of its user is changed, and the open connections of that user are closed. The tokens of the other users are not touched, and nobody is signed out by the update. Tokens still have no expiry date
- **A user created again does not inherit tokens**: the tokens of a deleted user were valid for a new user of the same name
- **The packet stream of the WebSocket logger needs a token**: while the logger was enabled, any device in the network could connect to `/ws/logger` and read every received radio packet without a login. The stream is now sent to signed-in users - the Packet Visualizer connects as the user of the browser, administrator or not - and to tools that connect with the logger token, which an administrator generates, replaces and revokes on the WebSocket Logger page. **A tool that connected without a login is refused after the update** until it is given the logger token, see **[WebSocket Logging Interface](https://hmbacher.github.io/genius-gateway/features/websocket-interface/#logger-token)**
- **A refused WebSocket client gets an HTTP error**: the event stream and the WebSocket logger answered every handshake and closed the connection afterwards if the client had no valid token. The handshake of such a client is now answered with `403 Forbidden`
- **Gateway settings and radio pins over the event stream**: every signed-in user got the events `gateway-settings` and `cc1101-pins` by subscribing, while their HTTP endpoints answer administrators only. The two events are for administrators now

## Firmware Update: Breaking Changes are Shown First
A release that changes something which needs attention - entities that Home Assistant creates anew, a setting that is gone - names it in its release notes as a breaking change. The gateway now shows these before it updates.

- **In the release list**: a release with breaking changes carries an icon; a click opens its release notes
- **Before the update**: a dialog lists the breaking changes of the chosen release and of every release the update skips, oldest first, each one a section that opens with a click on its heading. **Update** can be clicked only after every section was open and the switch *I have read the breaking changes* is on. The update button of the header asks the same way
- **Uploaded files**: the gateway cannot tell which version a file holds; the confirmation dialog says that nothing is checked
- **Home Assistant**: the update entity names the versions with breaking changes in its release summary - Home Assistant installs without a further question
- `/rest/github-release?all=true` lists them per release as `breaking`

See **[Breaking Changes](https://hmbacher.github.io/genius-gateway/setup/system/#breaking-changes)** and, for how release notes name them, **[Release Notes](https://hmbacher.github.io/genius-gateway/development/release-notes/)**.

## Home Assistant
- **Several gateways on one Home Assistant**: up to v1.7.0 a smoke detector or alarm line that two gateways have registered was one device in Home Assistant, and it showed what the gateway that announced it last received - an alarm only the other gateway received did not arrive there, and nothing told. Every gateway now announces its smoke detectors and alarm lines as devices of its own, with its MAC address in their IDs, so several gateways go together without a setting. **The update re-creates the smoke detectors and alarm lines in Home Assistant, on every gateway**: at its first MQTT connect the gateway removes them there and announces them again. The MQTT topics of the states stay. **The entity IDs stay only where Home Assistant builds the same ones again** from the names of today - they change for a detector or line that was renamed after Home Assistant first registered it, after a switch of *Update entity IDs when a detector's location changes*, and for IDs changed in Home Assistant; history, automations and dashboards follow the entity ID. Only manual changes in Home Assistant are lost - a name, area or icon set there; the names and areas from the gateway come back by themselves. Automations that use a *device* trigger of a smoke detector or alarm line must be set up again. Home Assistant has to be running during the update. See **[Several gateways on one Home Assistant](https://hmbacher.github.io/genius-gateway/setup/connections/#several-gateways)**
- **Smoke detectors and alarm lines removed while the broker was not connected leave Home Assistant after all**: their discovery messages and states stayed on the broker, and Home Assistant kept showing the devices until they were removed there by hand. After every MQTT connect the gateway now looks at what the broker retains below its own base topic and clears what belongs to a smoke detector or alarm line it no longer has. It clears its own messages only, nothing while its list of detectors (or lines) is empty, and nothing while a detector file is unreadable and the notice about it is not acknowledged. The warnings of the web interface say which case applies. See **[Removed Smoke Detectors and Alarm Lines](https://hmbacher.github.io/genius-gateway/features/smart-home-integration/#leftovers)**

## Bugfixes
- **Overall alarm state after a restart**: a smoke detector that was alarming when the gateway restarted was still shown alarming, but the overall alarm state of the gateway - the alarm topic over MQTT and what the gateway refuses during an alarm (radio off, a discovery, ending a line test) - said there was none until the next change of a smoke detector. It follows the smoke detectors from the start now; the alarm lasts until the detector reports its end or it is ended with **End all active alarms**
- **MQTT connection ended while messages arrived**: the MQTT client gave an incoming message 20 ms to arrive in full. A message that came in two TCP segments further apart than that ended the connection - `Network timeout while reading MQTT message` in the log - and the gateway connected and published everything anew. It hit bursts of retained messages, as the gateway receives them when it looks for leftovers after a connect. The client now waits up to a second for the rest of a message it has begun to read (`src/MqttMidMessageWait.cpp`)
- **Home Assistant: the link of an alarm line led to the start page**: after a restart of the gateway, *Visit* on the device page of an alarm line opened the start page of the gateway instead of the Alarm Lines page - until the alarm lines were saved again
- **Local time of a new gateway was an hour behind**: the time zone a gateway starts with was named Europe/Berlin, but its rule was London's. The time was right as soon as the time settings had been saved once
- **Signal Probe ended as an alarm line action**: after every sweep of a Signal Probe the Alarm Lines page announced "The triggered action finished successfully", and the transmission state of the last line action was published over MQTT again
- **A new WebSocket connection could be closed right after it opened**: when a client of the event stream or of the WebSocket logger broke off, the gateway asked its web server to close that connection. If the connection had ended there by itself in the meantime and a new client connected at that moment, the request hit the new client. The web interface connected again by itself, a tool saw a reset connection. Rare in normal use; provoked in a test, 10 of 200 new connections were closed that way, now none
- **"Header fields are too long" behind a reverse proxy**: the gateway took 2 KB of header fields per request. A browser that reaches it through a reverse proxy sends the cookies of every service of that domain with each request, and the proxy adds its own headers - above 2 KB the page did not load. The gateway takes 8 KB now
- **Firmware update dialog waited without an end**: a firmware upload or download that was turned away before it reached the update - as with "Header fields are too long" above, or by a reverse proxy - left the dialog at "Waiting for update..." with no way to close it but reloading the page. The dialog now shows that the update could not be started, with the HTTP status, and can be closed. A file the gateway itself refuses keeps its own message
- **Acoustic readout ended with "CRC checksum error" now and then**: a browser that cannot deliver the sound of the microphone in time puts a moment of silence into it. Everything after that silence was read at the wrong place, and the readout had to be repeated. The silence is now taken out again before the sound is decoded
- **A smoke detector saved without a location was named "null"**: a program that saved a smoke detector over the REST API with the location `null`, or without the field, got the word "null" as its location - and Home Assistant an area of that name. A change that left the field out replaced the location the same way. A smoke detector without a location now has none, and a change that names no location keeps it. The web interface was not affected
- **A new connection could be closed in place of a WebSocket that ended**: when a WebSocket ends - a page is left or loaded again, a tool disconnects - the web server closes its connection, and it could close a connection that was opened at that very moment as well. A second visitor then got an empty page until he loaded it again (2 of 30 times in a test, while another browser kept reloading the Packet Visualizer); a tool saw a reset connection. The close now reaches the ended connection only
- **`features` event without data**: the event carried `null` instead of the feature flags, and every new subscription sent it to all subscribers again
- **Connections are closed the way the web server asks for**: before it closes a connection - before a restart above all - the server waits up to 2 s for the browser to confirm what was sent last (SO_LINGER). The network software was built without that option, so every connection was closed at once. It is built with it now
- **A client that reset its connection was logged as an error**: the log line about the end of a connection asked for the address of the client - a connection the client has reset has none any more. The result was `Error getting client IP` as an error, followed by `ws[0.0.0.0][47] disconnect`. The line now names the client, and there is no error

## Web Interface
- **Room for more connections**: the web server holds 16 connections instead of 13 before it closes the least recently used one - several browser tabs and tools at the same time lose their live connection less often
- **Collective alarm lines show what they are paired with**: on the Alarm Lines page a line set to H.0, H.1, H.2, H.4, H.5 or H.7 names the lines a collective alarm crosses to - `A, B` for H.0 - and the alarm lines on the gateway that fall under them; those lines name the collective alarm line in turn
- **WebSocket Logger page**: the logger token and the URL with it, each with a button to copy it. The token is not shown unless asked for - dots stand in its place, also in the URL, until the button with the eye is clicked; the list of connected clients says who each client is - the user it signed in as, or the logger token. The warning that the logger can cost packets is gone - it does not since v1.7.0
- **"Line not known" instead of "Line required"**: the list of smoke detectors marked an old radio module without a rotary position as if an entry was missing. The entry is optional since v1.7.0 - the next radio packet of the module brings the position
- **Home Assistant Integration card without standing boxes**: what the integration does and what the setting *Update entity IDs when a detector's location changes* means is behind an info icon each. The warning about renamed entities shows while the setting is being switched on, not for as long as it is on. On a phone the label of the setting no longer reaches past the card
- **Loading spinners without "Loading..."**: a card that is still loading shows the spinner alone. A text stays where it says what is waited for - the connection of the Packet Visualizer, the wiring test
- **Switches look the same everywhere**: Gateway Settings, WebSocket Logger, Packet Visualizer, the activity log and the firmware update showed the switch right of its text and in another text size than the other settings pages. They follow the other pages now - the switch first, then its text
- **One Apply button on every settings page**: the button that stores the settings of a card was named **Apply Settings** on some pages and **Save** on others, with or without an icon, and sat at a different distance from the settings on almost every page. It is named **Apply** everywhere now and sits at the same place: on the right below the settings, with a line above it in a card and without one in a section inside a card. On the Access Point page it has a row of its own
- **Smaller changes**: *Gateway Settings* is the last entry of the Gateway menu, not the first. An empty Smoke Detectors page points to **Find smoke detectors** next to the "+" button. The button that deletes all smoke detectors carries the bin of the other delete buttons, and the one that clears the packet log of the Packet Visualizer is red

- **PDF report: fonts without Greek and Cyrillic**: the fonts of the report made up 467 KB of the firmware and are down to 206 KB - the room is needed elsewhere in the firmware. All four styles and the Latin letters of every European language stay; a Greek or Cyrillic letter, in a location for example, is printed as an empty box

## Documentation
- **Line test and network test: the collective bit**: only a network test carries it, and only if DIP 3 (*Send Collective Alarm*) of the module that starts it is on; a line test is always sent without it and stays in its own line. The protocol analysis said since v1.7.0 that the bit does not depend on the kind of test
- **Forwarding: the hop counter**: observed on air now - the originator sends `0x0F`, each module that passes a packet on lowers it by one (`0x0E`, then `0x0D`), and a forwarded copy keeps the serial number of its originator. A module passes a packet on once, so `0x0D` does not mean that it cannot hear the originator. The ConfigCheckProbe and the CommissioningProbe carry `0x0F`, not `0x00` as the protocol analysis said
- **Several gateways on one broker**: the Smart Home Integration page said that gateways share a broker without conflicts. That holds for the gateways themselves - a smoke detector or alarm line that two gateways have is one device in Home Assistant
- **Icons shown as text**: three icons of the published documentation - *cloud-check*, *cloud-off* and *plug-connected* - appeared as their code because their pictures were missing

## Development
- **Dev server no longer reloads on the first visit of a page**: the dependencies it found one by one are named up front
- **Regression suite**: the firmware under test downloads v1.7.0 from GitHub (`--github-update-to`)
- **`src/LingerClose.cpp`**: with SO_LINGER, lwIP can free a connection without waking the web server that waits in its close - when the client has ended its side first and acknowledges the last data and the FIN of the gateway in two packets. The web server then stopped for good; a proxy such as the dev server ends every WebSocket that way. The file wraps `tcp_close_ext` (`-Wl,--wrap`) so that the FIN of such a connection waits until the data is acknowledged, and the build stops if the flags for it are missing
- **Cytoscape.js** (MIT) draws the map of the Radio Survey. Like pdfmake it is not part of the bundle every page loads: the build copies it to `static/cytoscape/`, and the page fetches it when the map is opened
- **`CORE_DEBUG_LEVEL` and `USE_ESP_IDF_LOG`**: the log level is a setting of the running gateway now, and the firmware is built with every log line (`CORE_DEBUG_LEVEL=5`). A firmware built with a lower value offers and uses the levels up to it. `USE_ESP_IDF_LOG` has to stay - a build without it stops with an error that says why: every line would be printed past the log by the task that logs it
- **`esp32-s3-devkitc-1` (no PSRAM) with the library options of the other environments**: the log lines of the libraries up to debug, 24 sockets, the web server waiting for its last answer at close, the MQTT queue drained at once, a refused WebSocket answered with `403`. Before, it used the libraries as the Arduino core ships them. The environment is built, but not tested on a device
- **Platform pioarduino 55.03.313** (Arduino core 3.3.13, ESP-IDF 5.5.6; was 55.03.39 with 3.3.9 and 5.5.4): the platform before asked for a SCons the PlatformIO core of today replaces, and the build ended at the link step. The web server of ESP-IDF 5.5.6 tells of a new WebSocket client in another way - every environment needs `CONFIG_HTTPD_WS_POST_HANDSHAKE_CB_SUPPORT=y` for it, and the build stops without it

# v1.7.0

## Saving the Smoke Detector List: Reception Without Gaps, Minimal Flash Wear
The radio modules repeat every message a few hundred times and forward it along their line, so the gateway never depended on a single transmission: the first message of an event has reached it at any time, in every version. Up to v1.6.2 the gateway did stop listening while it wrote the list of smoke detectors to flash - the whole list, after every status change, alarm or activity log entry - and so leaned on that redundancy. This release is an optimisation for safety without compromise: the gateway keeps receiving whatever else it is doing, and a change wears the flash as little as possible.

- **Every copy of a message is received, from the second one on as well**: the copies of a message follow each other without a pause, and when the gateway had handled the first copy of a change, it emptied the receive buffer of its radio chip - with the second copy coming in. The second and the third copy of every status change and alarm were lost that way, in every version and whatever else the gateway did. The copy that is coming in is left alone now
- **The WebSocket logger no longer holds up the reception**: with a client connected - the Packet Visualizer or a logging tool - every packet was sent to it by the task that receives the radio packets, which waited for the network meanwhile (81 ms measured once, nine copies lost). A task of its own sends now; if a client cannot keep up, packets are left out for the client, not for the gateway
- **Counters of the reception**: the radio page shows what the gateway counted since its start - packets received and how many of them were repetitions, wrong checksums, overflows of the receive buffer, restarts of the receiver, and packets that were not handled or not sent to logger clients. Administrators can also read them from `/rest/cc1101/statistics`
- **Receiving and handling are two tasks**: the task that receives the radio packets only reads them from the radio chip and hands them on. What a packet means for the smoke detectors, the alarm lines and MQTT is worked out by a task of its own, right below it in priority - so no lock and no network connection can hold up the reception. Measured: with the web interface fetching the whole list of fifty smoke detectors without a pause, one event in three used to lose 4 to 20 copies; now none does
- **Receiving and saving are separated**: a task of its own writes, at the latest 5 seconds after a change. Start and end of an alarm are written at once, and a restart writes what is pending first
- **A file per smoke detector**: a change writes the file of that detector instead of the whole list. A file that cannot be read costs that one detector, not the list - administrators are told in a dialog until one of them confirms it
- **Minimal flash wear**: a change writes one or two blocks of flash - the file of the detector it concerns - instead of every block the list fills (46 with fifty smoke detectors, about 10 with eleven), and changes within 5 seconds share one write
- **No task is stopped while the flash is written** on the boards with 8 MB of PSRAM (Genius Gateway hardware, Seeed XIAO ESP32-S3): the code runs from PSRAM there. That takes about 3.2 MB of it; the System Status shows the remaining 5.2 MB as the size of the PSRAM
- **After a power cut during a write** the list is the old one or the new one, and what the write left behind is removed at the next start
- **A restart right after an import** no longer cuts the write of the import off - it waits for it

| With 50 smoke detectors | v1.6.2 | Now |
| --- | --- | --- |
| Copies of a radio message received while its change is saved, of 600 sent | 1 to 49 | 600 |
| Longest time the gateway does not listen after the first copy of a change | 5.5 to 6 s | none - 11 ms between two copies, as they are sent |
| Blocks of flash written for the change of one smoke detector | 46 | 1 to 2 |
| Saving the change of one smoke detector | 5.5 to 6 s | 0.45 s |
| A file that cannot be read costs | the whole list | one smoke detector |

Good to know:

- After a crash or a power cut the changes of the last 5 seconds can be missing - a status flag, an activity log entry. Alarms are not among them, and what was published over MQTT is not affected
- The list of the older versions stays on the gateway as it was at the upgrade, for going back to an older firmware
- The boards with 2 MB of PSRAM and without PSRAM write the small files as well, but a write still stops the other tasks for a moment

See **[Saving the Device List](https://hmbacher.github.io/genius-gateway/development/persistence/)** for the concept, the full comparison and the measurements, and **[Going Back to an Older Firmware](https://hmbacher.github.io/genius-gateway/setup/system/#going-back-to-an-older-firmware)**.

## Radio Off
A gateway that must not react to radio traffic for a while - a productive one next to a test set-up that sends made-up packets - had to be unplugged. Its radio can now be switched off for a limited time.

- **Reception and transmission off**: the gateway neither receives nor transmits. Alarm line actions and the Signal Probe are refused meanwhile
- **It cannot stay off by mistake**: the time is limited (15 minutes to 4 hours in the web interface), the radio comes back by itself when it is up and with every restart - nothing is stored. It is not switched off while a smoke detector is alarming, since the end of the alarm would not be heard
- **Card *Radio Off* on the radio page**, for administrators, with a confirmation; a refusal of the gateway stays on the card
- **A red banner on every page** while the radio is off: what it means, the time that is left, and for administrators a button to switch it on again. The radio indicator in the top bar shows a crossed-out ear
- **What is sent over the radio is not offered meanwhile**: line test, fire alarm and commissioning of an alarm line and the Signal Probe are disabled
- **Home Assistant**: the gateway device has a diagnostic sensor *Radio* (listening, off, not ready)
- **API**: `POST /rest/cc1101/radio` (administrators); `GET /rest/cc1101/status` and the `cc1101_status` event carry the mode `off` and the seconds that are left

See **[Radio Off](https://hmbacher.github.io/genius-gateway/setup/system/#radio-off)**.

## Web Interface
- **The version of the firmware** is shown in the footer of the navigation, and at the bottom of every page where the navigation is hidden (on a phone). The tooltip names the build

## Old FM Basis / FM Pro Modules: Rotary Position from Radio Packets
- **The rotary position of an old module is taken from its radio packets**: every packet carries the position of the module's rotary switches at the offsets 3, 8 and 13 - for old FM Basis and FM Pro modules now confirmed by a capture ([#33](https://github.com/hmbacher/genius-gateway/issues/33)). Like the alarm line, the gateway takes it over from the first alarm, status change or line test of the detector, and *Line required* goes away by itself. Until then the position can still be entered by hand
- **A packet replaces a position entered by hand that does not match**: the module itself knows how it is set, and the gateway sends line test, fire alarm and commissioning for the rotary position of the line's detectors. A matching entry is marked as confirmed. Device Details and the edit dialog say where the position comes from; saving the edit dialog unchanged keeps a position taken from a packet as such
- **A new acoustic readout of the same module keeps a learned rotary position** - before, only one entered by hand was kept

## Old FM Pro Modules: Taken Off Its Base, Put Back
- **An old FM Pro reports when its detector is taken off its base and put back** (telegram `0x33/0x04`, not forwarded, [#33](https://github.com/hmbacher/genius-gateway/issues/33)). The detector gets an entry in its activity log - *Taken off its base*, *Put back on its base* - and the packet visualizer names the telegram
- **The *Dismounted* status is not touched**: it is a fault of its own, announced by a status change. When an old FM Pro raises it and what ends it is still open

## Bugfixes
- **Home Assistant update entity read "up to date" before anything was checked**: after every start - and for good without an internet connection - the gateway named the installed version as the latest one until its first check at GitHub had succeeded. It now names none until then; Home Assistant shows the entity as unknown
- **Install command from Home Assistant**: any message on the install topic started the update when one was available - a retained one again at every connect. The gateway now acts on `INSTALL` only and ignores retained messages
- **PDF report fetched the WiFi settings**: to name the gateway in the footer, the browser read the complete WiFi settings - passwords included. `GET /rest/wifiStatus` now carries the `hostname`, and the report takes it from there
- **Loading alarm lines from a file asks first**: the file replaced all alarm lines at once, a wrong file removed every one of them and its Home Assistant device. With alarm lines on the gateway, a dialog now tells how many the file holds and lists the ones that would be removed or renamed
- **Rotary position of an old radio module that nobody chose**: the editor of a smoke detector with an old FM Basis / FM Pro preset the rotary switches to A.0, and saving stored that as entered by hand. The editor now starts with *Not known*, the entry is optional, and nothing is stored that was not chosen - the gateway takes the position from the next radio packet of the module. The extra dialog that asked for it after a readout is gone; the position is set in the editor
- **Deleting while Home Assistant cannot be told**: the gateway tells Home Assistant over MQTT that a smoke detector or an alarm line is gone. With the integration enabled and MQTT switched on but the broker not connected it could not, said nothing, and the device stayed in Home Assistant for good. The confirmation dialogs now warn in that case and name what would stay behind - when a detector or an alarm line is deleted, with *Delete all*, with an import that drops detectors and with alarm lines loaded from a file - so the action can be aborted and repeated once MQTT is connected. Over REST the answers of `device/delete`, `import/commit` and `POST /rest/alarm-lines` carry `"haInformed": false`
- **Alarm line in Home Assistant without a readout**: the entities *Alarm Line ID* and *Alarm Line* of a smoke detector were unavailable until an acoustic readout, although the gateway learns both from the radio packets of the module. Each is now available as soon as its value is known
- **Home Assistant offered an update that could not be installed**: a newer release without a firmware file for the board of the gateway showed as "update available", and *Install* did nothing. Such a release is no longer offered, as in the web interface
- **Lists announced as disabled**: a screen reader announced every button in the list of smoke detectors and in the list of WiFi networks as disabled - the lists were marked disabled as a whole while no drag handle was held
- **Release check that fails says why**: the header and the Firmware Update page said "Cannot reach GitHub - check your internet connection" for every failure, also when GitHub had answered that its limit of requests (60 an hour per public IP address) was used up. `GET /rest/github-release` now tells the cases apart (`error_code`: `unreachable`, `rate_limited` with `retry_at`, `refused`, `bad_answer`), and the web interface words them accordingly

- **MQTT topics and the discovery prefix are checked by the firmware**, not only by the web interface: a topic with a wildcard, set over the API, made the broker drop the gateway - again after every reconnect, so alarms no longer reached MQTT and Home Assistant. An update with an invalid alarm, fault or value tree topic or discovery prefix now changes nothing (HTTP 400)
- **The alarm line list is checked by the firmware too**: `POST /rest/alarm-lines` stored the same ID twice, empty names and names of more than 100 characters, and cut a list of more than 100 lines without a word. Such a list is refused now (HTTP 400)
- **A new discovery prefix cleared nothing**: everything was published under the new prefix, and Home Assistant kept the device of the old one, reading topics nobody wrote any more. What was published under the old prefix is cleared first
- **A gateway setting that is left out keeps its value**: `POST /rest/gateway-settings` with one option set all others back to their default. The web interface and the Home Assistant switches were not affected
- **Import with the same device ID twice**: the list then held two smoke detectors with one ID, the second could neither be edited nor deleted. Such an import is refused
- **A smoke detector registered from its alarm got its alarm line only with its next packet** and stayed in the group of unknown lines until then
- **End alarms dialog on a phone**: since v1.6.2 the dialog was wider than the screen and cut off on both sides
- **Endless "Checking for updates..." for non-admin users**: the release check runs for administrators only, every other user saw its spinner for good. The non-admin user also got links to the smoke detector list, which sent them straight back
- **Packet Visualizer could not copy over http**: "Copy packet data to clipboard" did nothing unless the page was opened over HTTPS. It copies now, and in the format of a saved file, so that a copied log can be loaded again
- **Report settings cut inside a character**: a text that went over its limit was cut at the byte - a two-byte character on the limit was cut in half
- **Crash at the start, now and then** ("Stack canary watchpoint triggered (ipc1)"): the gateway came up with the second attempt. A task of the system got a larger stack
- **System Status read the whole firmware image with every request** to tell its size, and reported a size of 0 when that failed while a file was written. The size is asked once

## Security
- **A token request without a user name crashed the gateway**: `GET /rest/generateToken` without the `username` parameter - an administrator request - dereferenced the missing parameter. It is answered with HTTP 400

## Memory
- **Less internal RAM per smoke detector**: every smoke detector held its own copies of the texts of its Home Assistant sensors. With 50 smoke detectors they take 32 KB of internal RAM instead of 89 KB

## Documentation
- **Testing**: a new page under *Development Insights* describes how a release is tested - against a real gateway, on the ways a user takes - with the stages, the bench, the safety rules and an overview of what every test file covers
- **Screenshots**: the System Status (PSRAM that is left with the code in it), the *End alarms* dialog and the alarm blocking counter (as they are since v1.6.2), the radio page; new ones for the question before alarm lines are replaced, the warning when Home Assistant cannot be told, and the editor of a smoke detector with an old radio module
- **Line addressing of old modules confirmed**: old FM Basis / FM Pro modules carry their line code like the X generation, also in the packets they forward; old FM Basis, old FM Pro and FM Pro X modules work together on a line set to A.1 - the "A.0 only" rule for mixed operation comes from the FM Basis X. The remark that a module without a line ID starts a commissioning of its own is gone: the commissioning had been started on the new detector
- **Line test and network test on old modules**: both are started on a detector taken off its base - the test button starts a line test (test mode `0x04`, now confirmed on air), the button of the radio module a network test (`0x06`, the value the gateway names *Start Network Test*). After every start - the line test of the gateway included - each module of the line runs the CommissioningProbe exchange, so the modules learn which ones they hear directly. The collective bit (flags `0x58`) comes from DIP 3 (*Send Collective Alarm*) of the sending module, not from the kind of test
- **Line test of the gateway confirmed on a line set to A.1**: all twelve modules, old and X, forwarded start and stop. The protocol page said the gateway sent every packet for A.0 up to v1.6.0 - it was up to v1.5.0
- **Offset 23 is a sequence number**: it counts the packets a module originates and says nothing about their content
- **Status not available**: why the radio module of a detector with an old module shows no status
- **Mount event of an old FM Pro**: what the telegram carries, what was observed and what is open - when an old FM Pro raises the Dismount fault, what clears it, the value *removed* that has not been seen on air. According to the manufacturer only the old FM Pro detects a dismounting; the *Dismounted* status is now described as reported on lines with an old FM Pro only
- **Captures by contributors**: the five captures from #33

## Development
- **A new version number rebuilds the web interface**: the build only rebuilt it when one of its source files had changed. After a version bump alone the firmware said the new version, its web interface and the `app_version` event the old one. Found by the regression suite on the first build of this release
- **Regression suite grown to about 1,200 tests** - every fault fixed in this release has a test that fails without the fix. New: the acoustic readout with recordings as the microphone of the browser, upgrades from v1.4.0 and from the release before, the gateway updating itself from GitHub, a factory reset, the settings pages that hold passwords (changed on the page, never read), profiles for a quick, a full and a release run. A used-up request limit of GitHub is waited out instead of skipping tests. The tests without hardware run in CI
- **Regression suite**: `rf/test_line_learning.py` checks that an old module takes its rotary position from a packet - also from a forwarded copy -, that a packet replaces a position entered by hand that does not match and confirms one that matches, and that an FM Basis X stays at A.0. `rf/test_gateway_transmits.py` checks end to end that the gateway sends its line test for the position the packets of an old module tell, and `ui/test_old_radio_module.py` the dialogs
- **Host test of the packet classification** (`tests/native/test_packets.cpp`, also in CI): the frames of the network test from #33 - network test start of a module with DIP 3 on (collective bit), forwarded copy, stop, the mount event `0x33/0x04`, the CommissioningProbe with the broadcast line ID
- **Host test of the activity log** (`tests/native/test_status.cpp`, also in CI): the copies of a mount event are one entry, without a valid clock as well, and a mount event leaves the status flags alone

# v1.6.2

## Bugfixes
- **Crash on the alarm of an unknown smoke detector** (since v1.3.0): with "Process alerts from unknown smoke detectors" on - the default - the alarm of a smoke detector the gateway did not know yet crashed the gateway. It restarted, and the alarm was lost. The task that receives the radio packets published the new detector's Home Assistant configuration itself and ran out of stack
    - The new detector - and an alarm line added from a packet - is now published by the task that publishes to Home Assistant anyway; the receiving task only asks for it
    - The receiving task no longer waits for the Home Assistant registry when it adds an alarm line or learns its line setting from a packet, and got more stack (5 KB instead of 4 KB)
- **The alarm blocking time blocked nothing**: "End all alarms" with a blocking time showed a countdown, but every alarm during that time was processed as usual. The blocking time now applies to the smoke detectors that were alarming when the alarms were ended
    - A new alarm of one of these detectors is held back. Every other smoke detector alarms as usual
    - An alarm that still lasts when the blocking time is over - by time or ended by hand - is raised then: a smoke detector announces an alarm only once, so a held-back alarm must not get lost
    - Ending the alarms while no detector is alarming blocks nothing and starts no countdown
    - Ending the blocking time by hand now stops the countdown on all open pages, not only on the one it was ended on. The `rem-alarm-block-time` event carries the number of blocked detectors (`detectors`)
    - The *End alarms* dialog says which detectors are ignored; the countdown names their number and can be ended by an administrator only

## Security
- **Settings a non-admin user could change**: the alarm publishing settings (simple alarm and fault topics, MQTT value tree), the report settings and the WebSocket logger settings accepted changes from every signed-in user - also from the non-admin user, who could, for example, switch alarm publishing off or point the alarm topic elsewhere. Only administrators can change them now; every signed-in user can still read them. The web interface offered these settings to administrators only, so only direct API calls are affected
- **Gateway settings and radio pins changed over the event stream**: a signed-in client - also the non-admin user - could change the gateway settings (e.g. "Process alerts from unknown smoke detectors") and the CC1101 pin configuration by sending the `gateway-settings` or `cc1101-pins` event over `/ws/events`, although their HTTP endpoints are for administrators only. Wrong pins switch the radio off. The two events now only report the state; changes go through the HTTP endpoints. The web interface never used this way
- **Core dump for administrators only**: `GET /rest/coreDump` answered every signed-in user. A core dump holds memory contents of the device. The endpoint and the *Core Dump* page are for administrators only now

## Documentation
- **HTTP API reference**: every endpoint is listed - single smoke detectors (add or change, delete, reorder), the chunked import, report settings, Signal Probe, CC1101 pins and status - with the login level the firmware applies; `GET /rest/time` was listed but never existed
- **WebSocket API reference**: events are MessagePack in binary frames, and a subscription names the event directly (`{"event": "subscribe", "data": "alarm"}`); the payloads of `alarm`, `new-alarm-line`, `alarm-line-action-finished` and `rem-alarm-block-time` are corrected, `alarm-line-action-started` is added, and `alarm-state-change` and `genius-device-added-from-packet` are removed - the firmware never sent them. The client examples are updated
- **Overview**: how the alarm blocking time works

## Development
- **Regression suite** (`tests/regression`, pytest): runs against a test gateway before every release - REST, WebSocket, MQTT, Home Assistant, the web interface, radio frames from a simulator and real upgrades from older releases. The checks that need no hardware run on every push, among them a comparison of the HTTP reference with the endpoints in the source

# v1.6.1

First regular release of the v1.6.0 changes - v1.6.0 was available as a pre-release for a few hours only. Coming from v1.5.0 or earlier, read the v1.6.0 section below as well: its features and upgrade notes are part of this release.

## Bugfixes
- **Gateway entities in Home Assistant got other entity IDs with v1.6.0 on installations from before v1.3.0**: v1.6.0 gave the entities of the gateway device itself - status, free heap, core temperature, last reset reason, firmware update, restart and the four switches - the `unique_id` they had up to v1.2.x. Home Assistant still knew the entities of that time and brought them back with their old entity IDs, e.g. `sensor.genius_gateway_status_2` instead of `sensor.genius_gateway_<mac>_status`. Gateways set up with v1.3.0 or later kept their entity IDs; smoke detectors and alarm lines were never affected
    - The entities of the gateway device now have a `unique_id` no earlier version used: `genius-gateway-<mac>_main_<object>`, e.g. `genius-gateway-1a2b3c4d5e6f_main_status`
    - On the first MQTT connect after the upgrade the gateway clears each of these configs once and publishes it again with the new `unique_id`. Home Assistant creates the entities anew and builds their entity IDs from device and entity name, as up to v1.5.0 - so an upgrade from v1.5.0 keeps the entity IDs, and the IDs that v1.6.0 changed come back. Entities renamed by hand after v1.6.0 keep their IDs as long as they match these names
    - The gateway records the switch in `/config/ha-identity.json` and does it only once. It clears these configs first, waits three seconds for Home Assistant to drop the entities, then publishes them anew
    - Customizations of these entities in Home Assistant (display name, icon, area, disabled) are lost once, as Home Assistant creates them anew; their history continues under the same entity ID

# v1.6.0 (withdrawn)

## Home Assistant: Entity IDs Follow the Detector Location
Home Assistant builds an entity ID once, when an entity is first registered, and never changes it afterwards - renaming a detector's location in the gateway left IDs such as `sensor.hallway_genius_plus_x_alarm_line` behind. A new opt-in setting makes the entity IDs follow the location (#24).

- **New opt-in setting in the Home Assistant Integration card**: "Update entity IDs when a detector's location changes" (`rename_entity_ids` in `/rest/haSettings`, off by default). With the setting off nothing changes
- **Detectors are named after their location** in Home Assistant, and every detector gets explicit entity IDs such as `sensor.living_room_alarm_line`. Without a usable location the serial number is used instead (`sensor.genius_12345678_alarm_line`), so clearing a location frees the location-based IDs
- **Changing a location renames the entities of that detector**: the gateway clears the detector's retained discovery configs, waits a few seconds and publishes them again with an explicit `default_entity_id`. An edit that does not change the resulting IDs triggers nothing
- **Switching the setting on renames all detectors at once**, as a single batch
- **Missed renames are caught up**: the gateway persists per detector which IDs it last announced to Home Assistant. A rename that could not be sent because MQTT was down is carried out on the next connect, also after a restart
- **Alarm handling is never held up**: the rename runs in its own task. The web server, the packet receiver and the alarm path are not blocked while the gateway waits for Home Assistant
- **Web interface**: the detector editor warns before a location change renames entities; a progress dialog follows the three steps (remove, wait, publish), lists the detectors and ends with "Sent to Home Assistant", since Home Assistant does not acknowledge the rename; without an MQTT connection a dialog explains that the rename is caught up later (new `ha-entity-rename` WebSocket event)
- **Import**: an import that changes the location of known detectors asks first and lists the changes, as it renames their entities. The import dialog then follows the gateway through all steps - upload, saving on the gateway, updating Home Assistant - and ends with one result: devices imported, file migrated, changes sent to Home Assistant or still to be sent on the next MQTT connect. Before, it reported success as soon as the upload was accepted, while the gateway was still saving (new `device-import` WebSocket event). The entity-ID update is one of these steps and no longer a dialog of its own after an import. The dialog can be hidden once the list is handed over and comes back with the result if something needs attention
- **References to the old entity IDs** in automations, scripts and dashboards must be updated. The recorded history and the long-term statistics follow the new IDs. Requires Home Assistant 2025.10 or newer

See **[Home Assistant Integration](https://hmbacher.github.io/genius-gateway/setup/connections/#home-assistant-integration)** for details and limitations.

## Overview Cards Open the Clicked Detector
Clicking a detector card on the Overview page now opens that detector directly, on top of the Overview, instead of switching to the device list.

- **Device Details / Alarm Log on click**: normal cards open the read-only **Device Details** dialog of the clicked detector, alarming cards open its **Alarm Log**. A **Details** button in the Alarm Log leads on to Device Details. Acoustic readout and changing the alarm line stay on the Smoke Detectors page
- **Edit from the Overview**: administrators get an **Edit** button in the footer of Device Details that switches to the **Edit smoke detector** dialog. Saving runs the same follow-ups as on the Smoke Detectors page (fault warning, manual line entry for old FM modules, offer to add an unknown alarm line) and shows the same warning before a location change renames Home Assistant entities
- **Read-only for other users**: users without administrator rights can open Device Details and the Alarm Log, but are not offered the edit action (the old link bounced them straight back to the Overview)
- **Overview works without administrator rights**: the detector list can now be read by every signed-in user (`GET /rest/gateway-devices`), so the Overview shows the cards to them as well - before, it stayed at "Loading devices..." forever. Changing detectors and ending alarms remain administrator actions
- **One editor for all flows**: adding, editing and replacing a detector now go through one shared editor and save path (`deviceSave.svelte.ts`). A failed save no longer opens the follow-up dialogs

## Battery Warnings and Fault Status over Radio
Smoke detectors announce more than alarms over the air: the 36-byte packet the gateway already received for alarms turned out to be a generic **status change** - a pair of masks over the detector's status flags (newly set / newly cleared) plus its serial number. Alarm start/stop is just the alarm-flag case. The gateway now evaluates every flag, so a **low battery**, **device faults**, **radio link faults** and **dismounting** are picked up live (issue #23).

- **One current status per smoke detector**: for every status flag the gateway keeps whether it is active or OK, since when, and where it learned it - from a status change received over the air or from an acoustic readout. The newest information wins per flag. Smoke detectors announce a flag only when it changes, so a flag the gateway has not heard about is **Unknown** rather than OK, and the status survives a restart. The readout no longer keeps a second copy of battery, detector fault and radio fault that ages next to the current status
- **Activity log per smoke detector**: one chronology of what the gateway recorded - the detector was added, acoustic readouts, status changes over the air, status resets and alarms (the newest 50 entries). The **Alarm Log** dialog became the **Activity Log**, with a switch "Alarms only"
- **Reset Status**: a button in the Device Details dialog discards the reported faults of a detector. They become **Unknown**, not OK - the gateway cannot check that a fault is gone. The overview card and the device list then read *Status unknown* until the detector reports again or is read out, also if its last readout is still current (`POST /rest/gateway-devices/device/reset-status`). Replacing a smoke detector (its serial number changes) starts status, activity log and alarm counter over by itself
- **Four conditions in the web interface**, used alike by the overview cards, the device list and the top-bar health indicator: alarm, fault, OK, unknown. Yellow now only means that a detector reports a fault; a detector without a current readout is grey instead of yellow. OK needs a current readout
- **Overview cards name the fault**: a status line shows one icon per fault and the fault in text, for a single fault with its date. A fault muted on the detector, chamber drift, a negative dirt forecast and warranty flags are hints and do not change the colour
- **Activity log for every detector**: the log button in the device list is always there, not only for detectors with alarms; without alarms the log opens unfiltered
- **Notification**: a toast names the detector and the fault whenever a detector reports a new fault (new `device-status` WebSocket event)
- **PDF report**: each device page carries the same *Current Status* block as the Device Details dialog - state, date and source per flag, *Unknown* for what was never reported. What only a readout reports is listed as *Readout Findings*. The alarm log at the end of a device page is now the full activity log, with the same entries and wording as in the dialog. In the overview table an alarm or a fault counts even for a detector without a readout
- **Home Assistant**: the existing **Battery**, **Smoke Detector State** and **Radio Module State** entities now show the current status and update live; a new **Dismount** entity (`tamper`) is added. Each of them is unavailable until its state is known instead of suggesting an unconfirmed OK
- **Simple fault publishing**: optional second topic (default `smarthome/genius-gateway/fault`) with the number of faulty and battery-low detectors and the faults per detector, configured alongside simple alarm publishing. Switching it off removes the retained message
- **Packets are classified by message family and type**: the type byte repeats across the message families, so the daily radio link supervision series of FM Pro X modules was shown as a CommissioningProbe request. Packets of a family the gateway does not know are shown as unknown
- **Packet visualizer**: status changes are decoded flag by flag - labelled *Start Alarm* / *Stop Alarm* for the alarm flag and *Status Change* otherwise
- **Device configuration file version 3**: the alarms moved into the activity log (`events`), `alarmCount` counts them, `status` holds the state per flag. Older files and exports are converted when they are loaded or imported. **Clients of `GET /rest/gateway-devices` that read the `alarms` list have to switch to `events`**

## Radio Link Supervision (FM Pro X)
FM Pro X radio modules with the DIP switch *radio link supervision* check their line once a day and report a module they no longer hear. The gateway now understands this: it shows which detector is missing, hours before the detectors start to beep, and when each supervised module was last heard. Contributed by danielrdt (#27), who captured and analysed the telegrams; rebuilt here on the status model above.

- **Reported missing**: a detector whose radio module is named in a "module missing" report gets this status. It counts as a fault on the overview, in Home Assistant (*Radio Module State*) and on the fault topic. The reporting detector gets an entry in its activity log; if the module stays missing the report comes up to three times, about five hours apart, which is counted on that entry (*3 times, last ...*). With the third report the reporting detector announces its radio link fault - the status flag already handled above - and stops supervising
- **Ends when the module is heard again or confirmed present**: the status ends with the next packet of that module, with the answer of another module that still hears it (*Module Present* - the module is only out of range of the one that reported it), or with *Reset Status*. All three are in the activity log. Ending it does not make the radio module OK: *Radio Module State* in Home Assistant goes back to what the radio link itself reported, and stays unavailable if that was never reported
- **A new commissioning clears the radio link fault silently**: the radio modules send no telegram for it, so the gateway keeps showing the fault of the reporting detector until *Reset Status*. A reset on the radio module itself is reported and shown
- **Last seen and signal**: for detectors with an FM Pro X module the device list and the Device Details dialog show when the module was last heard, the dialog also how strong. The values are kept in memory only: after a restart a module is *not heard* until its next packet (`GET /rest/gateway-devices/runtime`, new `device-runtime` WebSocket event)
- **Home Assistant**: two more diagnostic entities for detectors with an FM Pro X module, *Last Seen* and *Signal Strength*, on a state topic of their own. They are unavailable until the module was heard since the gateway started
- **Packet visualizer**: the telegrams of the supervision are named - *Supervision Series*, *Supervision Roll Call*, *Module Missing* and *Module Present* with the module they name, and the *Line Clock* with its time and day counter. The series was shown as a CommissioningProbe Request before - both have the same type byte and length
- **Documentation**: the protocol analysis describes the telegrams with their byte layout and captured examples, explains how the supervision works, and says how far each statement is verified by the manufacturer's product information and by captures. The two telegrams of family `0x11` that accompany a supervision round are only partly understood
- **API**: an activity log entry can carry `count` and `last` - a report that was repeated while its cause lasted
- **Not yet seen on a line with more than two modules**: the captures come from the contributor's line with two FM Pro X modules. *Module Present* has not been captured yet. A test of this version on a supervised line is pending. FM Basis X modules do not supervise their line, so nothing changes for installations without FM Pro X

## Smoke Detectors Grouped by Alarm Line
Installations with several alarm lines get their smoke detectors in one group per line, in the smoke detector list and on the Overview. Contributed by danielrdt (#27).

- **One group per alarm line**, under a heading with the name of the line, the number of its detectors and how many of them are alarming or have a fault. Detectors whose line is not known - no acoustic readout yet - form the last group
- **Only when there is more than one line**: with a single alarm line nothing changes. A button above the smoke detector list switches between groups and one list; the choice is kept in the browser and applies to the Overview as well
- **Reordering stays**: detectors are dragged inside their group; the one saved order is kept
- **Groups can be folded**: a click on a heading in the smoke detector list hides the detectors of that line; the heading keeps showing how many of them are alarming or have a fault
- **Line names for every user**: the groups are named after the alarm lines. For that the list of alarm lines can now be read by every signed-in user (`GET /rest/alarm-lines`); changing it stays with administrators

## MQTT Value Tree
A third way of publishing over MQTT, for smart home systems other than Home Assistant: every value of every smoke detector and alarm line on a topic of its own, as plain text - `true` / `false`, a number or text, no JSON. Contributed by danielrdt (#27).

- **Opt-in, with a settings card of its own** under Connections → MQTT: on/off and the root topic (default `genius-gateway/<mac>`; `treeEnabled`, `treeBaseTopic` in `/rest/alarm-publishing`)
- **Per smoke detector**: alarm, location, serial numbers, alarm line, the status flags (`battery_low`, `device_fault`, `radio_fault`, `dismounted`, `reported_missing`) and, for FM Pro X, `last_seen` and `rssi`
- **Per alarm line and overall**: name, alarm, number of alarming and faulty detectors
- **Nothing is assumed**: a value that is not known has an empty payload; a status flag gets a value once it was reported or read out
- **Only changes are published**, everything again after a reconnect; deleting a detector, switching the tree off or changing the root clears the old topics
- **Cleans up after itself**: with every full publish, retained topics of smoke detectors and alarm lines that no longer exist are cleared - only topics of the tree's own layout, nothing else under the root
- **Does not get in the way of alarms**: the tree publishes in the background, in batches, never from the packet receiver. When everything is published again, the alarm topics go out first and a value that changes meanwhile is sent ahead of the rest

## Line Setting of Alarm Lines (Rotary Switches)
Radio modules react only to packets of their alarm line ID **and** their line setting - the line they are set to with their rotary switches, e.g. `A.3` (Hekatron: *Linie*). Up to now the gateway sent every action for A.0, the fixed line of the *FM Basis X*: on lines of *FM Pro X* or old modules set to anything else, line test, fire alarm and commissioning from the gateway had no effect. Each alarm line now has a line setting, and the gateway sends its actions for it.

- **Automatic by default**: the line setting comes from the smoke detectors of the line - A.0 for an *FM Basis X*, the rotary position of an *FM Pro X* from its readout or its radio packets, the position entered by hand for an old module. Detectors set differently: the most frequent one. Not known: A.0, as before
- **Set by hand**: the edit dialog of an alarm line offers *Automatic* or any valid line (A.0 - G.9, H.0, H.1, H.2, H.4, H.5, H.7), also when the line is created by hand - the way for a line without registered detectors
- **Taken from radio packets**: a line that is added automatically takes the line setting of the module that sent the packet. An automatic line whose detectors do not tell it takes it from the next packet of the line. Packets of a gateway are never used
- **Detectors learn their rotary position**: the packets of an *FM Pro X* tell it, also without an acoustic readout
- **New *Line Setting* column** on the Alarm Lines page (a badge on phones) with the one line the gateway sends for: light grey where it does not matter (only *FM Basis X*, or not known), otherwise a badge whose colour tells where it comes from (black: smoke detectors, primary: set by hand, secondary: radio packet), and a yellow one with the number of smoke detectors that are set to another line. Those detectors carry a badge with their line in the *Smoke Detectors* column, so it is clear which ones would have to be set again. The tooltip tells where the line setting comes from, the info icon of the column explains it
- **Warning before an action**: when smoke detectors of the line are set to another line, the confirmation of line test, fire alarm and commissioning names them and warns that they will not react
- **The *Acquisition* column is now called *Source***, the ID moved below the name, and the line actions fit in one row
- **Export and import** carry the line setting (`lineCodeSource`, `lineCode`). Files of earlier versions import as *Automatic*
- **Smoke Detectors column**: lists every detector of the line, also the ones registered from radio packets only

See **[Alarm Lines Management - Line Setting](https://hmbacher.github.io/genius-gateway/features/alarm-lines-management/#line-setting)**.

## Old FM Basis / FM Pro Modules
Observations on an installation with radio modules that have rotary switches, reported by aoswald82 (#33), corrected two assumptions the gateway was built on: old modules get a 32-bit alarm line ID at commissioning as well, and the rotary position is not just a label - it is transmitted in every packet and decides, together with the alarm line ID, which modules work together.

- **Alarm line learned from radio packets**: a registered detector takes its alarm line over from the packets of its radio module - an alarm, a status change, a line test, a telegram of the radio link supervision. For old modules that is the only source: an acoustic readout does not report their line and they do not answer the range test. For every other module it keeps the alarm line current after a new commissioning. A known alarm line is only replaced by a packet the module transmitted itself
- **Detectors with old modules appear under their alarm line**: in the groups by alarm line and in the *Smoke Detectors* column of the Alarm Lines page, which is no longer hidden on installations that only have old modules. The rotary position is still entered by hand; entering it or editing the detector no longer clears the alarm line ID
- **Range test explains old modules**: old modules do not answer the range test. Their signal icon no longer shows *Out of direct range*; the icon's tooltip, the survey dialog and the PDF report say that these modules give no answer
- **Protocol documentation corrected**: the bytes 3, 8 and 13 of every packet are the line code - the rotary position - of the addressed line, the originator and the forwarder. The section on line addressing describes the receive and forward rules and the collective alarm lines (H), and no longer claims that the rotary position is never compared or that the line ID of an old module follows from its rotary switches
- **Packet visualizer shows the line code**: the header of every packet names the rotary position of the addressed line, the originator and the forwarder (for example `A.3`, or `Any`)
- **Packets for the right rotary position**: modules set to another position than the one in a packet do not react to it - a line test sent for another position was observed to be ignored and not forwarded. The gateway now sends for the line setting of the line, see *Line Setting of Alarm Lines* above

## Home Assistant: Last Reset Reason
The gateway device in Home Assistant gets a diagnostic sensor **Last Reset Reason**: why the gateway last restarted - power-on, software restart, exception, watchdog, brownout and so on. Contributed by aoswald82 (#37).

- **The same texts as in the web interface**: the sensor shows what *Reset Reason* under System → System Status shows
- **An enum sensor**: Home Assistant knows every possible value and offers them in automations, for example to get notified after a watchdog or brownout reset
- **No new topic**: the value is part of the existing diagnostics state (`reset_reason`)

## Home Assistant: Entities Become Unavailable While the Gateway Is Offline
Up to now Home Assistant kept showing the last state of every entity when the gateway had lost its connection or had died - a smoke detector stayed *clear* although nobody was listening. Suggested by aoswald82 (#31).

- **Every entity follows the MQTT status topic**: the entities of the gateway, the smoke detectors and the alarm lines turn *unavailable* while `genius-gateway/<mac>/status` says `offline`
- **The Status sensor shows the connection**: `online` or `offline`, instead of an `online` that could never change
- **Existing conditions stay**: a value that is unknown until a detector reported it is still unavailable for that reason; both conditions have to hold
- **How fast**: at once for a restart. If the gateway just disappears, after one and a half times the MQTT keep alive - about three minutes with the default of 120 seconds
- **Visible change**: after every restart of the gateway its entities are unavailable for a few seconds

## Line Test and Network Test Told Apart
The packet that starts a line test also starts a network test. The byte that was taken for a start/stop flag is a test mode: `0x04` starts a line test (about 15 minutes), `0x06` a network test (about 30 minutes), `0x00` stops either. The assignment follows from the durations of the two tests, 15 and 30 minutes, which are the ones the manufacturer states; it is not yet confirmed on air which of the two values is the line test.

- **Start Line Test now starts a line test**: the action of an alarm line - in the web interface, over the REST API and as the Home Assistant button - sends test mode `0x04`. Up to v1.5.0 it sent `0x06`, which by this assignment starts a network test of twice the duration
- **Both tests are recognised and named**: the gateway and the packet visualizer tell *Start Line Test*, *Start Network Test* and *Stop Line / Network Test* apart, each by its exact test mode value. A line test start with test mode `0x04`, as smoke detectors send it, was not named by the packet visualizer before; a test packet with an unknown mode is shown as unknown
- **Automatically added alarm lines are named after their ID**: `<ID> (automatically added)` instead of a sentence about the packet they were learned from - the name shows up wherever the line does, e.g. in the packet visualizer. Lines are also learned from a network test start. Lines that already exist keep their name
- **Documentation**: the protocol analysis describes the test mode byte, with the evidence and a captured line test start

## WebSocket Logger: Connected Clients
The WebSocket Logger page lists the clients that are connected to the logger right now.

- **Laid out like the MQTT page**: the status on top - *Active* / *Disabled*, the URL to connect to and, under the heading *Connected Clients*, one entry per connected client - and the settings below
- **One entry per connection**: what connected - the built-in *Packet Visualizer*, a tool that named itself, or the browser / tool from its User-Agent - with IP address and port, how long the connection has been open, and how many radio packets and how much data were sent to it
- **No client connected** is shown as such; URL and clients are only listed while the logger is enabled
- **Clients can name themselves** with `?client=<name>` in the URL; the Packet Visualizer connects as `packet-visualizer`
- **Switching the logger off disconnects the clients** that are still connected - before, they stayed connected and received nothing
- **REST API**: `GET /rest/wslogger/clients` (admin)

See **[Connected Clients](https://hmbacher.github.io/genius-gateway/features/websocket-interface/#connected-clients)** for details.

## Home Assistant MQTT Topic Restructuring
The Home Assistant topic tree carried a redundant namespace level and derived its identity from the user-editable **Device Name**, which duplicated the gateway's MAC address in every state topic and made renaming the gateway a destructive operation. Both are fixed.

- **Redundant namespace level removed**: base topics collapse from `{prefix}{namespace}/{device_id}/…` to `{prefix}{device_id}/…`. The namespace was always a literal string prefix of the device ID that followed it, so it carried no information - nothing subscribed to it and Home Assistant never saw it, since discovery payloads always name their topics explicitly

    ```
    v1.5.0  homeassistant/genius-gateway-1a2b3c4d5e6f/genius-gateway-1a2b3c4d5e6f-1a2b3c4d5e6f/genius-123/diagnostics/state
    v1.6.0  homeassistant/genius-gateway-1a2b3c4d5e6f/genius-123/diagnostics/state
    ```

- **MAC address no longer duplicated**: the device ID was built as `slugify(deviceName) + "-" + MAC`, while the factory-default device name already ended in the MAC - producing `genius-gateway-<mac>-<mac>`. Topic identity is now derived from the compile-time firmware name, so the MAC appears exactly once
- **Renaming the gateway is now safe**: the **Device Name** is purely cosmetic and feeds only Home Assistant's display label. Previously it drove the topic namespace, the discovery `node_id`, and `device.identifiers`, so a rename silently re-registered the gateway as a *new* device in Home Assistant and abandoned the old one - along with all its retained discovery configs - as an unremovable ghost
- **Sub-devices no longer go stale on rename**: a sub-device captured its topic namespace once, when it was created, and never re-synced. After a rename the gateway published under the new tree while every smoke detector kept publishing under the old one. With a stable identity this cannot happen
- **Automatic cleanup of the old topic tree**: on the first MQTT connect after the upgrade, the gateway clears every retained discovery config and state message it previously published under the old paths, retiring each old config immediately before publishing its replacement so Home Assistant reclaims the entity ID instead of suffixing the new entity with `_2`. Smoke detectors and alarm lines are untouched by the migration - their topics never contained the device name and their `unique_id` is unchanged, so Home Assistant updates them in place and their history and automations survive
- **Known issue - gateways that were connected to Home Assistant with a version before v1.3.0**: the new identity of the gateway device is the one it had up to v1.2.x, before v1.3.0 put the MAC address into the default device name. Home Assistant still knows the entities of that time and brings them back with their old entity IDs (e.g. `sensor.genius_gateway_status_2` instead of `sensor.genius_gateway_<mac>_status`) - only the entities of the gateway device itself, not smoke detectors or alarm lines. Rename them in Home Assistant to the entity IDs they had before; fixed in v1.6.1

See **[Home Assistant Integration](https://hmbacher.github.io/genius-gateway/setup/connections/#home-assistant-integration)** for upgrade details and the two things worth verifying afterwards.

## Documentation
- **MQTT topic reference corrected**: the documented discovery config topic pattern (`{discovery_prefix}{component}/{topicNamespace}/{gateway_device_id}/…/config`) never matched the firmware, which has always published to a flat single-level `node_id` as the Home Assistant discovery spec requires. All topic examples now reflect the actual v1.6.0 layout
- **Status Change packet**: the protocol analysis describes the former *Alarming* packet as the generic status change, with the full flag table and a captured battery warning

## Bugfixes
- **WiFi never reconnected after an outage of more than two minutes**: the gateway reconnected after a short outage, but stayed offline for good - until it was power-cycled - when the access point was gone for more than two minutes. Two minutes after a disconnect the WiFi status changes to a value the gateway took for "connection attempt in progress", and from then on it waited instead of trying. Reported by aoswald82 (#30)
    - The gateway now keeps track of its own connection attempts: an attempt has 20 seconds to end with an IP address, then it is dropped and the gateway scans again. This also ends the state "connected to the access point, but no IP address"
    - After 5 minutes offline, and again every 5 minutes, the WiFi interface is restarted. The gateway itself is never restarted because of WiFi, so it keeps receiving its smoke detectors
- **Tall dialogs could not be scrolled on iOS Safari**: on an iPhone the add / edit smoke detector dialog could not be scrolled, its lower fields and buttons were out of reach. The dialogs scrolled on a full-screen wrapper that does not take touches, so iOS Safari did not scroll it; on a short screen the part above the centre was also cut off, in every browser. The dialog box is now limited to the screen height and scrolls itself. Reported and tested by aoswald82 (#35)
- **Reset Reason showed "Unknown reset reason (11)" for some resets**: a reset by the USB peripheral, by JTAG, after an efuse error, a power glitch or a CPU lock-up had no text in the System Status. These reasons are named now
- **Restart when a smoke detector or alarm line was added or removed while the gateway published to Home Assistant**: after every MQTT connect, and after applying the Home Assistant settings, the gateway republishes all entities in a background task - a few seconds with many detectors. Adding or deleting a detector or an alarm line during that time changed the lists that task was working on and could crash the gateway (present since v1.3.0). The Home Assistant registry is now locked per device while it is published: a change waits for the device in progress instead of pulling it away
- **Web interface held up for seconds after applying the Home Assistant settings**: the gateway republished every entity before it answered the request, so **Apply Settings** showed no reaction for about five seconds with a dozen detectors. The republish now runs in the background and the gateway answers at once. The button shows a spinner and is locked while a request is under way - switching the integration off still removes all entities before the gateway answers
- **Radio packets could be missed while a browser did not respond**: the gateway sent web interface events (alarm state, packet log, system values) straight from the task that emitted them and waited up to 60 seconds for every client that did not take the data - for example a browser tab on a phone in standby. The alarm state was sent by the task that receives the radio packets, so during that wait further packets were lost: in a test the all-clear of an alarm was never processed and the alarm event reached other browsers 56 seconds late. The first alarm message to MQTT / Home Assistant was not affected. A client now gets one second to take an event and is disconnected if it does not (browsers reconnect by themselves), and the alarm state is sent by a task of its own
- **Retained states of deleted detectors and alarm lines stayed on the broker**: deleting a detector or an alarm line removed it from Home Assistant, but its last state message (`…/smoke/state`, `…/transmission/state`) stayed retained on the broker. Removing a device now clears the retained states of its entities as well; a rename of entity IDs keeps them, as the entities are published again right away. Turning the Home Assistant integration off clears them too (#38)
- **Home Assistant buttons ran their action several times after MQTT reconnects**: the gateway subscribed the command topics of all Home Assistant buttons and switches again whenever it republished its entities - after every MQTT connect and every change of the Home Assistant settings. The MQTT library keeps every subscription and cannot remove one, so a single press ran the action once per reconnect (observed: twice after two reconnects), and the memory for the subscriptions grew with every reconnect and every re-created alarm line. Each topic is now subscribed only once; a republished or re-created entity replaces the handler, and a removed one gives it up. A press runs its action exactly once
- **Alarms reached Home Assistant up to ~15 seconds late after a detector was saved**: MQTT messages that the gateway queues (states and diagnostics) left at only one message per second. Saving a detector republishes the diagnostics of all detectors, so an alarm received right after it had to wait behind them - about one second per detector. The gateway itself always registered the alarm at once; only the way to MQTT was held up. The queue is now drained at up to 50 messages per second. Applies to the `gg-v1_0`, `seeed-xiao-esp32s3` and `esp32-s3-devkitc-1-n8r2` builds
- **Radio module status and DIP switches of an acoustic readout were shown under the wrong names**: two bit fields of the readout were decoded in the wrong bit order - the radio state flags (readout byte 20) were mirrored and the DIP switches (byte 30) misplaced, with different mappings in the readout parser, the Device Details dialog and the PDF report. A set **Radio Link Supervision** switch, for example, appeared as *Send Collective Alarm*, and a **Remote Alarm** flag as *FM Fault*. **Radio Status: Fault** in Device Details and in the PDF report was derived from the wrong two bits as well. The bit order now follows the Hekatron apps (Genius Control and Genius Home), from one shared definition for parser, dialog and report
    - Only readouts of radio modules that report one of these bits are affected; modules that report `0x00` in both fields (as an FM Basis X without set flags does) were always shown correctly
    - Stored readouts are corrected without a new readout: the gateway stores the two bytes unchanged, only their interpretation was wrong
    - The [acoustic readout documentation](https://hmbacher.github.io/genius-gateway/reverse-engineering/acoustic-readout/) lists the corrected bit tables
- **New connections were refused after about nine**: the web server may hold 13 connections and closes the least recently used one beyond that, but the network stack had only 16 sockets for everything - web server, MQTT, mDNS, time sync. They ran out first: a new connection was reset and the web server never got to close an idle one. Two browser tabs on the gateway were enough to lock out a WebSocket logger client or the Packet Visualizer. The network stack now has 24 sockets
- **Packet Visualizer stayed disconnected without saying so**: when its connection to the WebSocket logger was refused or lost - gateway restart, too many connections, logger switched off - it kept showing "Waiting for packets...". It now connects again by itself (after 2 s, then waiting longer up to 15 s) and shows while it has no connection; a disabled logger is checked again every 10 s

# v1.5.0

## Direct-Link Signal / Range Survey
Measure how well each radio module is heard **directly** by the gateway - bypassing the mesh - to help place devices and diagnose weak links. The gateway sweeps the network with a **ConfigCheckProbe** direct-range reachability probe and records the best signal it hears back from each module.

- **Range test from the device list and alarm-line editor**: broadcasts the ConfigCheckProbe and collects the direct responses; each responding module's best **RSSI** and the **time of measurement** are stored per device (`rssi` / `lastRangeTest`)
- **Signal indicator on the smoke-detector list**: a signal-strength icon shows each device's last measured direct-link quality at a glance
- **Progress and result dialogs**: live progress while probing, then a summary of which modules answered and how strongly
- **New "SignalProbe" alarm-line acquisition source**: a device's alarm line can be acquired/confirmed from a direct-range survey response, alongside the existing sources
- **PDF report "Direct Link (Signal / Range Test)" section**: exported reports now include a per-device signal/range-test section with the measured RSSI and timestamp

## Robust Packet Classification by Message-Type Byte
Packets are now identified by the radio module's on-air **message-type byte** (offset 27), with packet length used only as a validator - replacing the previous length-only heuristic.

- **Fixes a misclassification**: a 36-byte frame can be either an **Alarm** or a **ConfigCheckProbe response**, so a ConfigCheckProbe response from a group-A / line-1 detector could previously be misread as **ALARM_STOP**. Keying on the message type eliminates that false read
- **Recognizes the ConfigCheckProbe family**: ConfigCheckProbe request/response packets are now decoded (message type, group/line, status) in the backend and the packet visualizer

## Packet Visualizer
- **Header field `Counter` renamed to `Remaining TX Time`**: bytes 2-3 are not a packet counter but the **remaining transmission time** - a countdown of the packet's repetition window. The visualizer label and the underlying field naming now reflect that

## Modal Dialog Title Icons
Every modal dialog now shows an icon beside its title, so add/edit/replace and info dialogs are recognizable at a glance and visually consistent across the app.

- **Title icons on all modal dialogs**: add/edit/replace flows (smoke detectors, alarm lines, users, Wi-Fi networks) show a context icon supplied by the opener, and single-purpose dialogs (device details, alarm log, wiring test, manual line entry, network scan, alarm ending) carry their own icon

## Alarm-Line Commissioning Trigger
Alarm lines can now kick off the wireless commissioning procedure (*Funk-Inbetriebnahme*) directly from the gateway, without needing to hold a physical radio-module button.

- **New "Start Commissioning" alarm-line action**: broadcasts the Alarm-Line Commissioning packet (`0x03`) for the selected line - functionally identical to mounting a smoke detector whose radio-module button was held for several seconds. Every detector already on that line enters ~15 minutes of commissioning mode (triple-tone, green blink every 8 s), during which detectors can be added or re-enrolled
- **No separate stop action**: commissioning mode is a receiver-side timer with no corresponding stop frame in the protocol, so it always runs its full ~15-minute course; the action is unavailable for the *Broadcast* line
- **Home Assistant button**: each alarm line's HA sub-device now exposes a fifth button, "Start Commissioning", alongside the existing line-test/fire-alarm controls
- **Alarm Lines page: new "Line Actions" column**: commissioning, line test, and fire alarm actions now live in their own column, grouped with subtle dividers and separated from "Manage" (edit/delete)

## Bugfixes
- **"Revert change" tooltip no longer hides behind the dirty-field accent bar**: on the SPI Pin Configuration selectors (and other dirty-tracked fields), the revert tooltip rendered underneath the red dirty accent bar - daisyUI draws tooltips at `z-index: 2` while the accent bar sits at `z-10`. The revert button now establishes its own stacking context above the bar so the tooltip is fully visible

# v1.4.1

## Manual Alarm-Line Entry for Old FM Modules
Old-generation radio modules (**FM.Basis** / **FM.Pro**) cannot expose a trustworthy alarm line: they transmit `lineId=0` over SmartSonic and the line byte on the wire is unreliable. The Genius Gateway now mirrors the official Hekatron app's behavior for these modules instead of silently trusting bogus readout data.

- **Manual line entry required for old modules**: acoustic readout and radio-packet data for FM.Basis/FM.Pro modules no longer populate the alarm line automatically. Devices with an old module and no line yet are flagged **"Line required"** in the smoke-detector list and details dialog, with a one-click path into the new rotary-switch entry UI (major `A`–`H` / minor `0`–`9`, with `H` disabled for FM.Basis since Sammelalarm is Pro-only)
- **Device details dialog adapted for old modules**: radio status, DIP switches, and interference are hidden for FM.Basis/FM.Pro (these modules never report them); the alarm line section shows the manually-entered rotary line or a "Set Alarm Line manually" action instead
- **Rotary line follows the physical module on swap/replace**: when a radio module is matched by serial number across a readout/replace flow, its manually-entered line is carried over so installers don't have to re-enter it for the same hardware
- **Config migration v1 → v2**: existing configs with an old-module device that has a (untrustworthy) line carried over from previous firmware are migrated - the stale `lineId`/`lineCharacter`/`lineNumber` are purged unless they were already flagged as manually entered
- **"Smoke Detectors" column hidden when no compatible hardware is installed**: the Alarm Lines page's smoke-detector-assignment column (desktop table and mobile cards) is only shown when at least one device has a radio module capable of automatic line detection (FM.MCP, FM.Basis X, FM.Pro X) - installations with only old FM.Basis/FM.Pro hardware no longer see a column that's permanently empty
- **New `InfoPopover` component**: a click-to-open, rich-HTML tooltip (supports multi-line text, links, etc.) styled to match daisyUI's tooltip look - used to explain the smoke-detector-assignment restriction inline next to the column header / "No devices" state

## Bugfixes
- **Packet visualizer byte view now highlights serial numbers/line/hops for unrecognized packet types too**: the summary row above the byte view already extracted these fields for any packet (known or not), but the byte view itself fell back to a plain, untyped byte dump for unrecognized types - an inconsistency between what was described and what was shown. The common 24-byte header (counter, both radio-module serials, line, hops, sequence number) is now rendered with the same typed/colored blocks regardless of packet type
- **Device export always includes `radioInterference` and `lineId`**: both fields were previously omitted when zero. A genuine `radioInterference` reading of 0.0% would silently disappear from the export, indistinguishable from a device that had never been read out. Similarly, a `lineId` of 0 (unassigned) would be absent. Both fields are now always written so consumers can rely on their presence
- **SPI Pin Configuration dropdowns no longer clipped at card boundary**: the lower pin selectors in the SPI Pin Configuration dialog were cut off by the settings card's overflow boundary. The card now uses `overflow-x: clip` / `overflow-y: visible` so dropdown lists extend below the card as expected
- **Update indicator no longer shows incompatible releases**: the topbar firmware-update badge now only lights up when a newer release includes an asset that matches the current build target. Previously, any newer release triggered the indicator regardless of hardware compatibility, and clicking it immediately offered to install a binary that would fail or brick the device
- **GitHub OTA download no longer sends an empty URL to the device**: when no compatible binary was found for the build target, the backend returned an empty `download_url`. The device then attempted an OTA connection to an empty hostname, failing with a DNS error. The `update_available` flag is now only set when a matching binary exists, and the UI adds a defensive guard as a belt-and-suspenders check
- **Re-selecting the same firmware file now re-triggers the upload**: after clicking Abort on the confirmation dialog, the file input was not cleared. Because the browser suppresses `change` events when the same file is picked again, the upload could not be restarted without first picking a different file. The input is now reset on Abort so any file - including the same one - opens a fresh confirmation
- **Clean LittleFS reformat after a flash erase no longer spams the log**: mounting a freshly erased LittleFS partition always fails once before the framework auto-formats and remounts it. Previously this surfaced as raw internal `esp_littlefs` errors ("Corrupted dir pair", "Failed to initialize LittleFS"). It's now reported as a single clear log line, and genuine future mount corruption is still surfaced the same way
- **No more spurious "Migrating device config from v0 to v2" on a fresh device**: applying default device-config state (no config file on disk yet) was mistaken for a v0 file needing migration, logging two no-op migration messages on every first boot. The migration logic now only runs when a `devices` array is actually present

# v1.4.0

## Frontend / Firmware Version Sync
- **Version mismatch banner**: when a cached web UI is running against a newer firmware, an amber banner appears with a **Reload** button. Prevents the UI and backend from getting out of sync after an upgrade
- **Browser cache control fixed**: `index.html` was previously cached as immutable for up to a year, meaning browsers could serve a stale UI shell long after a firmware upgrade. It is now served with `no-cache` so the shell is always revalidated

## Device Details & Diagnostics
- **Radio Status badge aligned with the Hekatron Genius Home app**: the "Radio Status: OK / Fault" badge in the Device Details dialog now uses the same source bits as the vendor app, fixing a disagreement between the badge and the per-bit flag list below it
- **"FM Module Flags" subhead** added to visually separate the badge from the flag list beneath it
- **`RemoteBattLow` and `RemoteError` shown as warnings, not errors**: these flags describe the state of another device on the radio line, so amber warnings are more appropriate than red fault indicators

## CC1101 - Runtime SPI/GDO Pin Configuration

The SPI and GDO signal pins for the CC1101 transceiver can now be changed at runtime via **System → CC1101 → Pin Configuration** - no reflashing required. The UI shows only valid GPIOs for the target board and warns about conflicts with pins claimed by other roles. Changes take effect immediately without a reboot. Existing installs without a saved config continue to use the compile-time defaults.

## Smoke Detector List - Scaling to 50 Devices
Up to 50 smoke detectors are now supported on ESP32-S3 boards with PSRAM. See the new **[Memory Considerations](https://hmbacher.github.io/genius-gateway/setup/memory/)** documentation page for details.

- **Per-device REST endpoints**: add, update, delete, and reorder operations now target individual devices, avoiding the payload size limits that the previous bulk-POST approach hit at higher device counts
- **Chunked import for bulk operations**: large device lists are uploaded in small chunks and committed in a background task, keeping the UI responsive and eliminating the 15–20 s blocking commit that previously starved the WebSocket keepalive
- **PSRAM used for large collections**: the device list, import buffer, and HA framework data structures are allocated from PSRAM when available, freeing internal heap for the rest of the system. Boards without PSRAM continue to work; only the practical device ceiling differs (`GATEWAY_MAX_DEVICES` defaults to 10 on non-PSRAM builds)

## Bulk Import Progress Dialog
Importing a large device list now shows a progress dialog with phase labels, a percentage gauge, and a working **Cancel** button. Cancelling cleans up the server-side session so a new import can start immediately.

## Packet Visualizer - Mobile-Responsive Redesign
The Packet Visualizer previously required ~1100 px of horizontal space, making it unusable on phones and tablets. It has been fully redesigned for any screen width while preserving the protocol-analyzer layout on wide displays.

- **Semantic summary header per packet**: a compact row of color-coded chips (source → destination, line, hop count, packet-type extras) gives a scannable overview without expanding the byte strip
- **Byte strip collapsed by default**: each packet row can be expanded individually via a chevron toggle; **Expand All** / **Collapse All** toolbar buttons control all rows at once
- **Dark-mode colors corrected**: static Tailwind palette colors that stayed as bright pastels on dark backgrounds have been replaced with proper `dark:` variants throughout
- **Old V1 components removed**: the pre-redesign component files are gone; the new components carry the canonical names

## UI Polish
- **Toolbar buttons disabled during initial load** on the Smoke Detectors and Alarm Lines pages, preventing premature saves, adds, or deletes against an empty list that hasn't loaded yet
- **Disabled button appearance unified**: explicit content-color overrides that caused inconsistent icon colors on disabled buttons have been removed; DaisyUI handles disabled state uniformly now

## Per-Field Dirty-State Tracking

Every settings form now tracks unsaved changes at the field level. Edited fields are highlighted with a red left-border accent and show an inline revert button to restore just that field. The save button is disabled when nothing has changed, and collapsible cards show a dirty indicator in the header with a one-click revert-all button.

Applies to: MQTT, Home Assistant, NTP, Access Point, WiFi, Gateway Settings, Report Settings, and the Users dialog.

## Form Validation

All settings forms now share a single validation layer, replacing ad-hoc per-page implementations.

- **Shared validators** used consistently across NTP, Access Point, WiFi STA, MQTT, Home Assistant, and all Genius-specific dialogs
- **Single `FieldError` component** replaces ~22 copy-pasted inline error blocks; all field error text is now consistently styled
- **Reactive validation**: the save button disables the moment input becomes invalid, rather than only on submit
- **Fixed regex anchoring**: IPv4 and hostname patterns previously allowed substring matches (e.g. `192.168.4.1---//` passed as valid); both are now fully anchored
- **DNS 2 correctly optional**: DNS 2 in WiFi static IP config is only validated when non-empty, matching firmware behavior

## Migration Service
The per-service migration hooks from v1.3.0 have been consolidated into a central **Migration Service** ([docs](https://hmbacher.github.io/genius-gateway/setup/system/#migrations)). Migrations are declarative records with configurable failure policies (`retryNextBoot`, `skipAfterRetries`, `abortBoot`). Upgrade behavior for existing devices is unchanged.

- **System → Migrations page**: shows every migration with its current state (applied / pending / not applicable / failed), including entries from older firmware versions that are no longer registered. Failed migrations can be retried from this page

## PDF Export - Smoke Detector Report

A new **Generate PDF Report** button on the Smoke Detectors page generates a printable audit document with an overview page and a per-detector page for each registered device. A progress dialog shows generation steps; the PDF opens or downloads on completion.

## Build
- **Auto-generated version files gitignored**: `AppVersion.h` and `version.ts` are stamped on every build, making the working tree permanently dirty. Both files are now gitignored; a pre-build script writes a stub when they are absent
- **Prebuild scripts skip unchanged writes**: avoids triggering unnecessary rebuilds when output would be byte-identical
- **Stale bundles wiped before interface rebuild**: orphaned JS files from previous builds were silently embedded into `WWWData.h`, inflating firmware size by ~1 MB per orphan. The build script now clears the output directory before rebuilding

## Bugfixes
- **Startup WDT from AnalyticsService cascade**: after an MQTT reconnect, the analytics loop could fire on every tick and trigger a watchdog reset. Fixed by updating the publish timestamp at the correct point
- **HA discovery republished on every MQTT reconnect**: the interval guard was bypassed on reconnect, compounding the above cascade. Fixed alongside the AnalyticsService patch
- **Topbar status icons stale after reconnect**: MQTT, WiFi, and CC1101 icons could show outdated state following a reconnect; now consistently derived from live WebSocket status
- **IconSelect dropdown clipped by viewport**: the option list overflowed off the right edge on narrow screens; now aligned to the button's right edge
- **Report settings field length limits corrected**: name fields (80 chars) and address fields (200 chars) now have distinct limits enforced in both firmware and UI
- **Duplicate device IDs in saved config corrupted the device list**: duplicate entries passed the startup deduplication check and both landed in the live list. Duplicates are now detected and skipped; the file is rewritten immediately to purge the corrupt entry
- **Device list cards unkeyed in `{#each}`**: Svelte could reuse stale DOM nodes when the list changed, causing ghost-state visual artifacts. Fixed by keying on `device.id`
- **WiFi connection mode select styled inconsistently**: the select is now wrapped consistently with the rest of the page's input fields and carries a dirty marker

# v1.3.0
## Upgrade Notes
When upgrading from v1.2.x, four persisted-settings files are affected. All migrations run transparently on first boot - no manual reconfiguration is required:

- **`mqtt-settings.json` is split into two dedicated files and then removed.** The pre-v1.3.0 file mixed two unrelated concerns: Home Assistant integration and simple alarm publishing. On first boot, the gateway splits it into:
    - `/config/haSettings.json` - HA enable flag and discovery prefix migrate from `HAIntegrationEnabled` / `HAMQTTDiscoveryPrefix` into renamed keys (`enabled`, `discovery_prefix`), alongside three new fields (`device_name`, `manufacturer`, `model`).
    - `/config/alarm-publishing.json` - `alarmEnabled` and `alarmTopic` are copied across unchanged. The REST endpoint moves from `/rest/mqtt-settings` to `/rest/alarm-publishing`.

    Once both new files exist, the legacy `/config/mqtt-settings.json` is deleted. Migration is order-independent: whichever service finishes its migration last performs the cleanup.
- **Smoke detector list is auto-migrated (v0 → v1).** Model enum values were renumbered (Genius Plus X: `0` → `3`, FM Basis X: `0` → `4`) and the obsolete `radioModule.productionDate` field is stripped on first load. New diagnostic fields introduced in v1.3.0 (drift state, dirt forecast, warranty flags, battery state, last self-test, radio interference, line/switch masks, etc.) default to zero/false and only populate after the next acoustic readout of each detector.
- **Alarm lines with reserved IDs are dropped.** Any alarm line previously stored with id `0` (None) or `0xFFFFFFFF` (Broadcast) is silently removed on load. Normally invisible; when `FT_ALLOW_BROADCAST` is enabled, the broadcast line is re-added automatically on boot.

All other persisted settings (WiFi, AP, NTP, MQTT broker connection, security, gateway flags, packet visualizer, WSLogger) keep their existing files and field names.

## Features

### Acoustic Smoke Detector Readout
- **Acoustic detection via microphone**: Read out a smoke detector's diagnostic data acoustically using the device running the web interface (phone, laptop, tablet)
  - A dedicated **Acoustic Readout** dialog guides you through the process step-by-step
  - The microphone captures and decodes the ultrasonic acoustic signal emitted by compatible Genius smoke detectors
  - Decoded data is shown live and imported directly into the detector configuration on confirmation
  - Includes audio test files and a WAV generator for development/testing

### Device Details & Diagnostics
- **Device Details dialog**: New per-device details view showing full smoke detector diagnostic data, radio module info, and alarm log in one place
- **Fault warnings after readout/import**: If a device has malfunctioning sensor values after a readout or import, a fault summary dialog is shown immediately, listing the affected detectors and faults
- **Smoke detector faults exposed as Home Assistant diagnostic entities** per smoke detector device:
  - Smoke chamber: drift value, drift defect, contamination forecast, coverage rate, warranty voided
  - Battery: voltage, state
  - Radio module: line number, radio state mask, radio switch mask, interference level, network fault
  - Last readout timestamp
  - All diagnostics published on a single shared state MQTT topic per detector

### Home Assistant Framework (Internal)
- Replaced the manual HA publishing approach with a full entity/device class hierarchy:
  `HADevice`, `HADeviceIdentity`, `HAEntityBase`, `HACommandEntity`, `HASensorEntity`, `HAActuatorEntity`,
  `HABinarySensor`, `HAButton`, `HASwitch`, `HASensor`, `HALight`, `HAGroupedSwitchPublisher`, `HAGroupedSensorPublisher`
- Sub-device support: each smoke detector and alarm line is now its own HA sub-device, enabling clean grouping in Home Assistant
- `HASettingsService`: HA configuration (enable/disable, MQTT prefix, device identity) is now a dedicated settings service with its own UI tab, separated from general MQTT settings
- Stable namespaced MQTT discovery topics - topic stays constant even when the device is renamed

### Home Assistant - General Improvements
- Gateway hostname and HA device name now include the unique device ID suffix by default, preventing collisions in multi-gateway setups
- Restart button correctly registered as a **Control** entity (not Diagnostic)

### Alarm Line Management UI
- **Live spinners reflect external trigger sources**: when a line test or fire alarm is triggered from Home Assistant or via MQTT, any open Web UI now shows the spinner on the corresponding alarm line for the duration of the transmission, instead of staying idle. Backed by a new `alarm-line-action-started` WebSocket event carrying `{lineId, action}`, emitted alongside the existing `alarm-line-action-finished` event

### Smoke Detector Management UI
- **Delete all detectors** button (trash-x icon) in the toolbar: removes all smoke detectors in one step after a confirmation dialog; disabled when no devices are configured
- **Import migration**: configuration files from older backup formats (v0) are automatically migrated to the current format (v1) on import, with a success notification and prompt to re-export; only files with a newer-than-current version are blocked
- **Alarm state handling on import**: if any device in an import file is marked as alarming, a dialog now asks whether to keep or clear the alarm state before sending to the backend
  - **Keep Alarm State**: imports as-is; connected integrations (e.g. Home Assistant) may trigger automations - useful for testing purposes
  - **Clear Alarm State**: resets `isAlarming` on all affected devices and closes any open alarm log entry with a new `ByImport` ending reason and the current timestamp
- **Alarming devices visually highlighted in the device list**: rows with `isAlarming === true` are rendered with the daisyUI `error` theme (`bg-error` + `text-error-content`) on both mobile cards and desktop rows, with a filled flame icon next to the location name to disambiguate "active alarm" from a generic error state; all inner status icons (OK, fault, readout age) inherit `text-current` on alarming rows so they remain legible on the red background
- **Top-bar health indicator** reworked with four states and is a link to the overview (`/`):
  - **Semitransparent heart** - no smoke detectors configured yet
  - **Green heart** - all detectors healthy (readout present and recent, no faults)
  - **Yellow `heart-exclamation`** - at least one detector has no readout, a stale readout (> 1 year), or any fault
  - **Red hexagon** - at least one detector is actively alarming
- **Overview device cards** are now links to the Smoke Detectors page
- **Overview device cards reworked with health-driven theming**:
  - **Blue (`bg-primary`)**: non-alarming, has acoustic readout, no faults, last readout ≤ 1 year ago
  - **Yellow (`bg-warning`)**: any of (a) no readout data, (b) one or more fault states, (c) last readout > 1 year ago
  - **Red (`bg-error`)**: alarming devices
  - Status icon stack in the top-right corner: flame icon on alarming cards only; on primary cards a "service ok" award icon; on warning cards a "no acoustic readout" microphone-off icon (case a), a fault icon (case b), and/or a stale-readout calendar icon (case c); foreign-detector indicator appended last
- **Fault status icon** changed from circle-x (ambiguous "close" appearance) to alert-circle, in both the device list and the overview cards
- Mobile-friendly card layout for the smoke detector and alarm line list pages

## Changed
- `ConfirmDialog`: added optional `onCancel` callback prop; cancel button now always closes the modal before invoking the callback (callers no longer need to call `modals.close()` themselves on cancel); added optional `cancelClass` prop; replaced `any` types with typed `IconComponent`/`Labels`; added `aria-modal` and `aria-labelledby` for screen reader support
- `InfoDialog`: added `variant` prop (`info`/`warning`/`error`) which drives the icon and button colour; variant icon is shown in the dialog title; replaced `any` types with typed `IconComponent`/`DismissDef`; added `aria-modal` and `aria-labelledby`
- `UriInput`: refactored from two-effect ping-pong (with fragile `writingValue` boolean flag) to a single-source-of-truth approach using `lastExternalValue`; initial field state is now seeded from the `value` prop at script init (was always `''` before the first effect ran); regex escaping hardened for scheme names that contain special characters; exposes a `dirty` bindable prop (tracks `lastSyncedAssembled`) for parent dirty-state detection
- `AcousticDetectionDialog`: retry button, 60 s live countdown, collapsible diagnostic log (`<details>`), ARIA live region (`role="status" aria-live="polite"`), `motion-reduce:animate-none` on animated elements
- MQTT settings page: dirty-state tracking now disables the **Apply** button when no changes are pending, including URI field changes fed via the new `UriInput.dirty` prop
- HA configuration tab: replaced `formErrors` state object with derived error flags; **Apply** button is disabled immediately when validation fails; `isValidDiscoveryPrefix` now checks `//` before stripping a trailing slash; inline error messages use slide-transition `<div>` elements
- Alarm indicator on the top bar now links to `/gateway/smoke-detectors` instead of `/` when no devices are configured
- Alarm log sorted newest-first
- Date/time formatting uses `navigator.language` with `'en-GB'` fallback throughout the UI
- Dead `bind:this` / `formField` binding removed from all settings forms - it was never read; inline `e.preventDefault()` replaces the `preventDefault()` wrapper function in all form `onsubmit` handlers
- `$state()` on typed settings objects now supplies explicit default values, eliminating svelte-check errors and undefined reads before the first REST fetch completes

## Bugfixes
- Fixed `AcousticDetectionDialog` crashing immediately on open with `this.callbacks.onLog is not a function` - the `onLog` no-op callback was missing from the `AcousticDetectionSession` constructor call
- Fixed alarm line with reserved ID `0xFFFFFFFF` (broadcast) being stored and published to HA when a readout returned that line ID: frontend `checkAndOfferAlarmLine` now guards against both `0x00000000` (unassigned) and `0xFFFFFFFF` (broadcast); backend `AlarmLines::update` silently skips both reserved IDs so a crafted PUT cannot persist them into `_state.lines`
- Fixed UTC timestamp parsing: `iso8601_to_time_t` was calling `mktime()` - which interprets a broken-down struct as local time - on what is actually a UTC struct, shifting all reconstructed dates by the device's UTC offset; replaced with a direct epoch calculation using the Hinnant civil-days O(1) formula (no platform `timegm()` dependency)
- Fixed device registration type being silently downgraded to `Manual`/`Packet` on plain edits (name, location change): the registration field is now only updated when the incoming PUT includes a `readoutTime`, preventing a frontend that omits the field from overwriting the stored registration type
- Fixed `HAGroupedSensorPublisher` callback leak: `HAService::onPublishAll` / `onUnpublishAll` now return a `CallbackId`; the publisher stores both IDs and removes them from `HAService` in its destructor, preventing stale lambda closures from accumulating in the callback vectors across repeated add/remove cycles (e.g. clear + import test runs). The `_alive` guard is kept as a belt-and-suspenders safety net for any in-flight invocation that races the removal
- Fixed HA device not removed from Home Assistant when HA integration is disabled: `HAGroupedSensorPublisher` and `HAGroupedSwitchPublisher` entities (gateway diagnostics, configuration switches) were not unpublished because there was no unpublish callback mechanism. Added `HAService::onUnpublishAll()` parallel to `onPublishAll()`; both publishers register an unpublish callback in `begin()`. Added `unpublishAll()` to `HAGroupedSwitchPublisher`. `HASettingsService` now calls `unpublishAll()` before `setEnabled(false)` so MQTT is still connected when the empty retained payloads are sent
- Fixed CC1101 initial reset sequence, improving startup reliability in some hardware setups
- Fixed HA discovery for dynamically added smoke detectors: `publishAll()` is now called so all diagnostic entities are announced immediately, not only on the next periodic publish cycle
- Fixed HA sub-device map being keyed on serial number instead of stable `device.id`, causing stale entries after device renames
- Fixed `iso8601_to_time_t` to accept ISO 8601 timestamps without a milliseconds component (e.g. from certain gateway exports)
- Fixed `radioInterference` being stored as a negative value when the radio module reports no signal; values are now clamped to ≥ 0
- Fixed simple alarm MQTT topic not being republished when `isAlarming` changes via REST (e.g. after importing alarming devices). Cached alarm state (`_isAlarming`/`_numAlarming`) is now derived from the device list inside `_updateAlarmingState()`, which detects any change and publishes - independent of the `ALARM_STATE_CHANGE` event that the previous gating relied on
- Fixed alarm log dialog showing "No data" for the End column on alarms ended by import: the end-time gate was hardcoded to `endingReason === 0 || === 1` and didn't recognize the new `ByImport` reason. The check now uses `endingReason !== AlarmActive`, and the ending-reason column shows a dedicated import icon for `ByImport`

# v1.2.1
## Bugfixes
- Fixed initial CC1101 reset routine, that caused CC1101 initialization to fail in some setups

# v1.2.0
## Features
- **Build-target-aware GitHub Firmware Manager in web interface**
  - GitHub releases are filtered client-side by build target - only `.bin` assets whose filename contains the device's build target (e.g. `seeed-xiao-esp32s3`) are considered compatible
  - A **Hide incompatible build targets** toggle is displayed when at least one release contains an incompatible asset; it is checked by default and can be unchecked to reveal incompatible assets
  - Incompatible assets show a red install button with a warning indicator; attempting to install one shows a confirmation dialog to prevent accidental installs
  - The `GET /rest/github-release?all=true` response now wraps the release list in an envelope (`{ build_target, releases }`) so the frontend receives the device's build target in a single request
  - The `GET /rest/systemStatus` response now includes a `build_target` field

# v1.1.2
## Bugfixes
- Fixed [Simple Alarm Publishing](https://hmbacher.github.io/genius-gateway/features/smart-home-integration/#simple-alarm-publishing) via [Alarm Topic](https://hmbacher.github.io/genius-gateway/api/mqtt-topics/#global-alarm-state-topic) ([Issue #7](https://github.com/hmbacher/genius-gateway/issues/7))

# v1.1.1
## Bugfixes
- Fixed missing MQTT Discovery publishes (due to async-enqueued messages filling the outbox faster than it could drain)
- Fixed MQTT command topic parsing for Alarm Line IDs > 2147483647

# v1.1.0
## Features
- Home Assistant Integration for Alarm Lines
  - One device for each configured Alarm Line
  - Start/Stop buttons for Line Test
  - Start/Stop buttons for Fire Alarm
  - Transmission State Entity
  - Discovery: automatic adding/removal in Home Assistant
- Home Assistant Integration for Genius Dateway
  - Central Genius Gateway device
  - Diagnostic information (free heap, core temperature)
  - Restart button
  - Genius Gateway Settings as Switches
  - Fully featured Update Entity, including version numbers, release name and update progress
  - Discovery: automatic adding/removal in Home Assistant
- Firmware Download from GitHub  
  Available releases can be downloaded and flashed via Web Interface (System/Firmware update)

# v1.0.1
## Bugfixes
- Fixed reconnect loop ([Issue #5](https://github.com/hmbacher/genius-gateway/issues/5))
- Fixed missing smoke detectors reading on initial login ([Issue #6](https://github.com/hmbacher/genius-gateway/issues/6))

# v1.0.0
Initial release