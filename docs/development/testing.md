---
icon: tabler/list-check
---

# Testing

Before a release, Genius Gateway is tested as its users use it: over REST, WebSocket and MQTT, in the web interface, in Home Assistant and over the radio - against a real gateway, not against a model of one. This page describes the concept behind the tests and gives an overview of what they cover. How to set up a bench and run them is in [`tests/regression/README.md`](https://github.com/hmbacher/genius-gateway/blob/main/tests/regression/README.md).

## :tabler-target: Concept

A gateway for smoke detectors has few lines of code that matter on their own and many places where things meet: a radio chip and a flash driver that share a processor, a broker that delivers retained messages at every connect, a Home Assistant that remembers every entity it ever saw, a browser that shows a page for days. The faults of the past releases were found at those joints, not in single functions. The tests are built accordingly:

- **A real device.** The tests run against a gateway on the desk - the *device under test* - with a real broker, a real Home Assistant and a radio simulator in range. What a test sees is what an installation would see.
- **The ways a user takes.** A setting is changed on the page of the web interface, a switch is flipped in Home Assistant, a status change arrives as a radio frame. Shortcuts into the firmware are not used.
- **Made-up installations only.** Smoke detectors, radio modules and alarm lines of the tests come from number ranges no real device has. A productive gateway next to the bench is never addressed; the radio stage only runs while it is proven not to listen.
- **Left as found.** Every test puts back what it changes. The last tests of a run check that nothing was left behind or lost - on the device, on the broker, in Home Assistant - and a run after which the device had to be repaired counts as failed.
- **A fault that is found stays found.** Every fault fixed since the suite exists got a test that fails without the fix. A fault that is known but not fixed yet is pinned by a test that is expected to fail, so the list of known faults is always true.
- **One run decides.** Before a release the whole suite runs once against the firmware file that is going to be released; the summary of the run names that file by its checksum.

Checks that need no device - the type check of the web interface, host tests of the pure C++ logic, the documentation build and the part of the suite that guards its own rules - run on every push in GitHub Actions.

## :tabler-list-details: Stages

The suite is written with [pytest](https://docs.pytest.org) and [Playwright](https://playwright.dev/python/). Its tests are sorted into stages by what they need:

| Stage | What it checks | Needs | Tests |
| --- | --- | --- | --- |
| **Static** | `svelte-check` finds no error in the web interface, the host tests of the C++ logic and of the acoustic decoder pass, the documentation builds without a warning | Nothing - runs in CI | - |
| **No hardware** | The safety rules of the suite itself, backup and restore, the HTTP reference against the endpoints in the source, the reception task against log output | Nothing - runs in CI | about 90 |
| **Bench** | The device under test is the right one, it is online, and - last of all - the bench is as the run found it | Device under test, broker | about 10 |
| **Device** | REST, WebSocket and MQTT behaviour, what Home Assistant shows | Device under test, broker, Home Assistant | about 480 |
| **Web interface** | Pages, dialogs and flows in a browser | Device under test | about 370 |
| **Radio** | Behaviour end to end, with frames a simulator sends: alarms, faults, supervision, line tests, what the gateway transmits itself | Radio simulator, productive gateway not listening | about 130 |
| **Upgrade** | A real upgrade from old releases, an update the gateway fetches itself, a factory reset - each time the saved flash is written back | Device under test on a serial port, firmware file under test | about 100 |

About 1,200 tests in 80 files at the time of writing (December 2026). A release run takes about two hours, 45 minutes of it for the upgrades from four old releases.

## :tabler-devices: The bench

- **Device under test** - a gateway that is not in productive use. The suite changes its settings, adds and deletes smoke detectors, restarts it and, in the upgrade stage, flashes it.
- **Productive gateway** - if one shares the broker or the radio range. The suite asks it for its identity and its radio status and switches its radio off for the time of the radio tests ([Radio Off](../setup/system.md#radio-off)); nothing else.
- **MQTT broker and Home Assistant** - the ones the device under test is connected to.
- **Radio simulator** - a second transceiver that sends the frames the tests give it. Every frame is checked before it is sent: made-up radio modules, made-up alarm lines. It also stands in for the smoke detector an [adoption](../features/alarm-lines-management.md#adopting-an-alarm-line) needs: an alarm line of the gateway exists only after the start of a line test was heard, so a test that needs one - for its actions, its entities in Home Assistant or the list of the page - has the simulator send that start (fixture `register_lines`). Such a test counts as a radio test in whatever stage its file is: it is left out by `quick` and runs only while the productive gateway does not listen.
- **Serial port** - the log of the device is recorded for the whole run, with a line per test. When the device stops answering, that log is the evidence. The upgrade stage uses the port to save and restore the complete flash.

## :tabler-alert-hexagon: Safety rules

A suite that deletes smoke detectors and transmits fire alarms must not be able to hit the wrong device. The rules are enforced in code, not left to whoever starts a run:

- Before the first test the suite checks the identity of the device under test. It stops if that is the productive gateway.
- Radio tests only run while the productive gateway is off or its radio is switched off - checked before every single radio test.
- The simulator and the device under test only transmit for made-up radio modules and made-up alarm lines.
- Before the first test the configuration of the device is saved to a file; after the last one, whatever is missing is put back.
- The suite publishes on the broker only below a test prefix. Commands to the device are sent by Home Assistant, as a user sends them.
- Settings that hold passwords are never read by the suite; it changes them on the pages of the web interface.
- Requests that must be refused are built to change nothing should they be accepted.

## :tabler-rocket: Running

Three profiles decide how much of the suite runs:

| Profile | Runs | A stage that cannot run |
| --- | --- | --- |
| `quick` | Everything but the radio stage, the upgrade stage and the test files marked slow - for a check during development, about 25 minutes | - |
| `full` | Every stage, about two hours | is skipped |
| `release` | Every stage | fails |

While a change of the web interface is being worked on, `--ui-base=<address>` lets the tests of the web interface open the pages of a vite dev server that passes its requests on to the test gateway, in place of the interface the firmware holds: the change is checked without a build. A release run refuses the option.

A release run names the firmware file under test. The upgrade stage installs that file over old releases by an OTA upload, as a user does it, and the summary of the run carries its checksum - the file that is released is exactly the one that was tested.

The gateway asks GitHub for the latest release, and GitHub answers a limited number of requests per hour and internet connection. A test that needs GitHub's answer is not skipped when that limit is used up: the run waits until the hour is over and goes on.

## :tabler-list-check: Overview of the tests

### Static checks and tests without hardware

| What | Checks |
| --- | --- |
| `svelte-check` | No type error in the web interface |
| `tests/native/test_tree.cpp` | The MQTT value tree: which topic carries which value, what is cleared |
| `tests/native/test_packets.cpp` | Classification of radio frames: packet families and types, line tests and network tests, forwarded copies |
| `tests/native/test_status.cpp` | Status flags and the activity log of a smoke detector: what a status change, a readout and a reset do |
| `tests/native/test_survey.cpp` | The radio survey: who hears whom from the answers of the radio modules, from packets that are passed on and from the radio link supervision, reports of missing modules, how often a module asked, the signal of the gateway, a guided line test, places on the map, limits |
| `tests/native/test_acoustic_decoder.mjs` | The decoder of the acoustic readout, run with Node.js: every test sound file is read, also with silence put into the sound the way a browser does it when it cannot deliver the microphone in time |
| `mkdocs build --strict` | The documentation builds without a warning - no dead link |
| `test_guard.py` | The safety rules themselves: wrong device refused, radio gate, frames of real modules and lines refused |
| `test_snapshot.py` | Backup and restore of the device under test, against a gateway that only exists in memory |
| `test_api_reference.py` | The HTTP reference against the endpoints in the source: every endpoint documented, with the login it needs |
| `test_rx_task_logging.py` | The log goes through the buffer in RAM, and nothing the task that receives the radio packets runs prints past it |
| `test_build_options.py` | Every build environment builds the libraries with the options the firmware relies on |
| `test_github_limit.py` | A used-up request limit of GitHub is waited out, any other failure fails the test |

### Bench

| File | Checks |
| --- | --- |
| `test_bench.py` | The bench is in the state a run needs: device reachable, the right one, broker and Home Assistant there |
| `test_left_as_found.py` | Runs last: no made-up data on the device, configuration as found, nothing retained below the test prefix, Home Assistant as found |

### Device: REST, WebSocket, MQTT, Home Assistant

| File | Checks |
| --- | --- |
| `test_access_rights.py` | Who may read what: nobody without a login, the non-admin user the status pages, the administrator everything |
| `test_write_rights.py` | Who may change what, and what a login is worth: wrong password, forged and unsigned tokens, every changing endpoint refused for the non-admin user |
| `test_event_stream_reconnect.py` | A client of the event stream breaks off and the next one connects at the same moment, 200 times: every new connection is kept |
| `test_new_connection_while_websockets_end.py` | WebSockets end - a page is left, a client breaks off, a client is gone before a busy web server answers its goodbye - while new connections ask at the same moment: every new connection gets its answer |
| `test_request_headers.py` | Requests with many header bytes - a browser behind a reverse proxy sends the cookies of every service of its domain - are answered: pages, REST and the event stream up to 8 KB; above that the gateway refuses and goes on answering |
| `test_half_closed_client.py` | A client that ends its side of a WebSocket first and keeps listening does not stop the web server |
| `test_ha_leftovers.py` | Retained topics of a smoke detector and an alarm line the gateway does not have are cleared after a full publish - not those of another gateway, and nothing with an empty list |
| `test_log.py` | The log: its settings are for administrators and refuse wrong values; the level applies at once, to the libraries too; access tokens never reach it; guests read up to their level; new lines come as events; files and syslog server get their lines; full files drop the oldest, within their limits; lines that wait when the files are switched off are written, but not into files deleted meanwhile; a syslog server that is not found holds up nothing |
| `test_token_end.py` | A new password ends the tokens of that user and closes its connections; a user created again does not inherit tokens |
| `test_settings.py` | Settings over REST are checked by the firmware, not only by the page: MQTT topics, report settings, visualizer and logger settings |
| `test_system_endpoints.py` | Status endpoints say what is true: system status, features, the release check and why it fails, the breaking changes the release notes name, WiFi, time, migrations, radio pins |
| `test_device_fields.py` | What the API keeps of a smoke detector: every field round-trips, odd values are handled, invalid ones refused |
| `test_import.py` | The chunked import of the smoke detector list: replaces the list, one session at a time, abort, expiry |
| `test_list_persistence.py` | What is on flash after the list changed - every kind of change, followed by a restart without a pause |
| `test_alarm_line_adoption.py` | Adoption of an alarm line without radio: what is refused, administrators only, the waiting state, no discovery meanwhile, the end after five minutes |
| `test_alarm_lines_api.py` | The alarm line list is checked by the firmware: duplicate IDs, empty and too long names refused |
| `test_event_stream.py` | The event stream: only a signed-in user gets events, subscribing and unsubscribing work |
| `test_firmware_upload.py` | A firmware upload that must be refused is refused, the reason is named, the device keeps running |
| `test_reset_reason.py` | The reason of the last restart in the system status, over MQTT and in Home Assistant |
| `test_radio_off.py` | The radio switched off for a limited time: rights, limits, refusal during an alarm, back by itself |
| `test_radio_statistics.py` | The counters of the reception: there, for administrators, starting at zero |
| `test_radio_survey.py` | The radio survey over REST: what it holds, who may change it, the arrangement of the map - stored, limited, kept over a restart -, what is refused |
| `test_value_tree.py` | The MQTT value tree: every value on a topic of its own, cleared when a detector goes, moved with its root |
| `test_wslogger_clients.py` | The WebSocket logger lists its connected clients and what it sent them; it admits signed-in users and the logger token only |
| `test_two_gateways.py` | Two gateways on one broker do not get in each other's way |
| `test_ha_own_devices.py` | Devices per gateway in Home Assistant: smoke detectors and alarm lines are announced under ids that end with the MAC address of the gateway, with the states on the topics of before; what another gateway announces for the same ones - a v1.7.0 one under the plain id, a v1.8.0 one under its own - stays through a publish, a restart and the search for leftovers, which clears leftovers of both forms; what an older firmware announced under the plain ids is cleared at the next start, before the new ones are announced; Home Assistant has them as devices below the gateway, and the same detector announced for a made-up second gateway becomes a second device whose entity IDs end with `_2`; the MQTT connection stays |
| `test_ha_availability.py` | Home Assistant shows everything as unavailable while the gateway is offline, and as before once it is back |
| `test_ha_controls.py` | The switch and the restart button of the gateway in Home Assistant; the three switches that went with v1.8.0 are gone there |
| `test_ha_settings_change.py` | Integration off and on, another discovery prefix, another device name - nothing of the old one stays behind |
| `test_ha_update.py` | The update entity: nothing claimed before GitHub was asked, installs on the install command only |
| `test_ha_alarm_line_entities.py` | The alarm line of a smoke detector in Home Assistant, as soon as it is known - also without a readout |
| `test_entity_ids_by_location.py` | Entity IDs that follow the location of a smoke detector |

### Web interface

| File | Checks |
| --- | --- |
| `test_header.py` | The indicators of the header: detector health, radio, WiFi, firmware update |
| `test_empty_state.py` | A gateway without smoke detectors says so and offers what makes sense |
| `test_overview_cards_radio.py` | The cards of the overview follow status changes over the air without a reload |
| `test_foreign_detector.py` | The alarm of a smoke detector the gateway does not know: its card appears, marked as taken from a radio packet |
| `test_alarm_blocking.py` | Ending alarms with a blocking time: which detectors are ignored, the countdown, ending it by hand |
| `test_grouping.py` | Smoke detectors grouped by alarm line, on the overview and in the list |
| `test_detector_dialogs.py` | The smoke detector list: add by hand, change the order by dragging, activity log, details, status reset, delete |
| `test_old_radio_module.py` | A smoke detector with an old radio module: what the details say, the rotary position from a packet and by hand |
| `test_acoustic_readout.py` | The acoustic readout: the browser gets recordings of twelve made-up smoke detectors as its microphone |
| `test_import_export.py` | Export and import of the smoke detector list, files of older formats, delete all |
| `test_lost_detector_dialog.py` | The notice about smoke detectors whose stored data could not be read |
| `test_mount_event_log.py` | The activity log shows a detector taken off its base and put back |
| `test_pdf_report.py` | The PDF report: an overview page, a page per smoke detector, the footer - without fetching the WiFi settings |
| `test_alarm_line_dialogs.py` | The Alarm Lines page: add by hand, the lines that are not registered, adopt with a line test, forget, edit a registered line and its colour, delete with confirmation |
| `test_alarm_line_files.py` | Export and import of the alarm lines: the page asks first and names the lines that go and the ones to adopt; a file registers no line |
| `test_line_setting.py` | The line setting of alarm lines: value, colour and tooltip of every case, the warning before a transmission |
| `test_ha_cut_off.py` | Deleting while Home Assistant cannot be told: the warning, aborting, the answers of the REST API |
| `test_radio_off_banner.py` | The radio switched off: the banner on every page, the indicator, switching on again |
| `test_radio_off_send_actions.py` | While the radio is off the pages do not offer what would be sent over it or needs it, the adoption included |
| `test_radio_statistics_card.py` | The card with the counters of the reception |
| `test_radio_survey_page.py` | The Radio Survey page: map and matrix and the buttons above them, radio links and links reported missing, the alarm lines below the drawing that choose what is shown, the legend that names only what is shown, weak spots, both directions to the gateway, a smoke detector dragged to its place, lock, back to the rings, the steps of *Find smoke detectors* - start, refusal, progress, choice of the alarm lines, result, adding what was found, an open line test -, what the page offers a non-admin user |
| `test_visualizer_decoding.py` | The Packet Visualizer decodes what it receives: packet type, detector, flags, sender and line by name |
| `test_visualizer_copies.py` | Copies of a frame are shown once and counted |
| `test_visualizer_file.py` | A packets log loaded from a file, the display settings, copy, save and clear |
| `test_visualizer_reconnect.py` | Packet Visualizer, logger page and a logging tool open at the same time |
| `test_mqtt_settings.py` | MQTT settings changed on the page: a broker that does not answer, another client ID |
| `test_mqtt_reconnect.py` | MQTT switched off and on again: offline, unavailable in Home Assistant, everything published again |
| `test_ha_card.py` | The Home Assistant Integration card: no box while nothing is about to change, the info popovers shown in full, the warning about renamed entities only while the setting is being switched on, nothing past the edge of the card at PC and phone width |
| `test_wifi_settings.py` | WiFi settings changed on the page: a network added, the order changed, removed again |
| `test_access_point.py` | The access point of the gateway switched on the page |
| `test_users.py` | A user added, made administrator and deleted - role and tokens follow every change |
| `test_jwt_secret.py` | The secret the tokens are signed with is changed: every old token stops working at once |
| `test_release_check_messages.py` | A release check that fails says why: GitHub not reachable, or its request limit used up |
| `test_breaking_changes.py` | Breaking changes before a firmware update, with made-up release lists: the icon per release and its link, the dialog with the changes of the chosen release and of those the update skips (not the installed one, older ones or pre-releases in between), the notes shown as text and never as HTML, one section open at a time and the first one at the start, the switch only once every section was open, no update before the switch is on, the plain question without breaking changes and when going back, the update button of the header, the warning for an uploaded file, the dialog at phone width |
| `test_firmware_update_dialog.py` | The firmware update dialog ends when an update could not be started: an upload or a download that is turned away before it reaches the update (made-up answers 431, 401, 502) shows the failure and can be closed, a second attempt starts afresh, a file the gateway itself refuses keeps the text of the gateway |
| `test_version_label.py` | The version of the firmware in the web interface, on every page |
| `test_log_page.py` | The Log page: the lines of the gateway live, filters, the log settings, what a non-admin user reads |
| `test_wslogger_page.py` | The WebSocket Logger page: the logger token generated, replaced and revoked |

### Radio

| File | Checks |
| --- | --- |
| `test_status_over_radio.py` | Alarm and faults announced with status change frames reach the smoke detector, its status and its log |
| `test_alarms_and_discovery.py` | Alarms and faults as other systems see them: MQTT topics, events, Home Assistant; unknown detectors |
| `test_link_supervision.py` | Radio link supervision: the daily series, "module missing" reports, "present" answers |
| `test_line_learning.py` | What the gateway learns from frames: the alarm line and the rotary position of a radio module |
| `test_lines_from_packets.py` | Alarm lines heard in line test and commissioning frames are listed, as lines that are not registered |
| `test_adoption.py` | The adoption of an alarm line: a line test or network test started at one of its smoke detectors makes it a line of the gateway, which ends the test; what is no proof; one at a time; ended by the user; what a line that is only heard cannot do; registered is kept over a restart and cannot be written |
| `test_mount_event.py` | A detector with an old radio module taken off its base and put back |
| `test_signal_probe.py` | The Signal Probe: answers of made-up modules, how well they heard it, stop, what is stored, modules out of range |
| `test_radio_survey_radio.py` | The radio survey over the air: the discovery with a made-up line - Signal Probe, choice, line test, end, alarm, restart -, which modules belong to the tested line, who hears whom from the answers of made-up modules, a packet that is passed on, the reports of the radio link supervision, forget - with the last module of a line its line test |
| `test_radio_survey_aborts.py` | A discovery ended in each of its steps - by the user, an alarm, the radio switched off, a restart -, ended by itself - no choice in time, *Skip line tests*, an alarm until the smoke detectors end the test -, an alarm line deleted while it runs: the end and its reason, the end of the line test on air or left open, and ending a test that was left open |
| `test_gateway_transmits.py` | The line tests the gateway sends itself, for the line setting of the alarm line |
| `test_alarm_line_actions.py` | Alarm line actions as other systems see them: events, the transmission sensor, the buttons in Home Assistant |
| `test_radio_off_radio.py` | A radio that is switched off: frames do not reach the gateway, it sends nothing |
| `test_reception_after_a_change.py` | What a change costs the reception: the copies right after the first one arrive, a slow logger client holds nothing up |
| `test_reception_counters.py` | The counters of the reception follow what comes over the radio |
| `test_writer_task.py` | What the reception changes is written to flash by the writer task, alarms at once |
| `test_value_tree_radio.py` | The MQTT value tree with frames over the air; an alarm is not held up by a full publish |
| `test_logger_counters.py` | What a logger client receives is what the gateway counts for it |
| `test_reception_while_logging.py` | Logging does not cost the reception: every copy received at every log level, with every output switched on |

### Upgrade

| File | Checks |
| --- | --- |
| `test_upgrade.py` | A real upgrade from old releases - one per format of the smoke detector file, and the release before the one under test: configuration migrated, MQTT topics tidied up, entity IDs in Home Assistant as before |
| `test_file_per_detector.py` | The smoke detector list as a file per detector: taken over from the single file, states a power cut can leave behind |
| `test_github_update.py` | The gateway updates itself from GitHub: errors are reported and change nothing, a release is downloaded, installed and runs |
| `test_factory_reset.py` | A factory reset wipes the configuration and writes the defaults |

The upgrade stage also replays what the gateway published during an upgrade for gateways with made-up identities, after Home Assistant was given three different pasts of such a gateway: in each of them the entity IDs must end up as Home Assistant builds them from device and entity name.
