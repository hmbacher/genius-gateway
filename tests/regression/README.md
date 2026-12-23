# Regression Suite

Tests that run against a real Genius Gateway before a release. They are written with
[pytest](https://docs.pytest.org) and talk to the gateway the way its users do: REST, WebSocket, MQTT,
Home Assistant and the web interface.

The concept behind the tests and an overview of what they cover are in the documentation:
[Testing](https://hmbacher.github.io/genius-gateway/development/testing/). This file is about the bench
and about running them.

## Stages

| Marker | What it checks | Needs |
|---|---|---|
| `bench` | The bench itself: the device under test is the right one, it is online, the safety rules | Dev-GG, broker |
| `device` | REST, WebSocket and MQTT behaviour | Dev-GG, broker |
| `ha` | Entities and states in Home Assistant | Home Assistant on the same broker |
| `rf` | Radio behaviour end to end, with packets sent by a simulator | Simulator, Prod-GG switched off |
| `ui` | The web interface in a browser | Dev-GG |
| `upgrade` | A real upgrade from an old release: configuration migration, MQTT topics, entity IDs in Home Assistant. An update the gateway downloads from GitHub itself. A factory reset: configuration wiped, defaults written. Each time the saved flash is written back | Dev-GG on a serial port, Home Assistant, `--firmware-bin` |

`test_guard.py`, `test_snapshot.py`, `test_api_reference.py`, `test_rx_task_logging.py` and
`test_github_limit.py` need no hardware at all; they also run in CI. `test_api_reference.py` holds the
HTTP reference against the endpoints in the source - every endpoint documented, with the login check the
code applies - and makes sure the access tests try every endpoint. `test_rx_task_logging.py` reads the
source: the log goes through the buffer in RAM, and nothing the reception task runs may print past it.

## The Bench

- **Dev-GG** - the gateway under test. The suite changes its settings, adds and deletes smoke detectors
  and restarts it. Use a gateway that is not in productive use.
- **Prod-GG** - a gateway in productive use that shares the broker or the radio range. The suite never
  talks to it, and it refuses to transmit while Prod-GG is on.
- An MQTT broker, and for the `ha` and `upgrade` stages a Home Assistant connected to it.
- For the `rf` stage: a radio simulator in range of Dev-GG that sends frames given over its REST API
  (`SIM_URL`).

The access data live in a file that is never committed, a plain `KEY=VALUE` list:

```ini
DEV_GG_URL=http://<address of Dev-GG>
DEV_GG_USER=<administrator>
DEV_GG_PASSWORD=<password>
DEV_GG_MAC=<MAC address of Dev-GG, 12 hex digits>
PROD_GG_MAC=<MAC address of Prod-GG, 12 hex digits>
PROD_GG_URL=http://<address of Prod-GG>          # optional, with the two below: see the safety rules
PROD_GG_USER=<administrator of Prod-GG>
PROD_GG_PASSWORD=<password>
MQTT_HOST=<broker>
MQTT_PORT=1883
MQTT_USER=<user>
MQTT_PASSWORD=<password>
HA_URL=http://<address of Home Assistant>
HA_TOKEN=<long-lived access token>
DEV_GG_SERIAL_PORT=<serial port of Dev-GG, e.g. COM5 or /dev/ttyACM0>
SIM_URL=http://<address of the radio simulator>
```

The file is looked up as `--bench-env <file>`, then `$GG_TEST_ENV`, then `.gg-test.env` in the
repository root. The non-admin user is the factory guest from `factory_settings.ini`.

## Safety Rules

They are enforced in code (`bench/guard.py`), not left to the person who starts a run:

- Before the first test the suite reads the MAC address of the gateway behind `DEV_GG_URL`. It stops if
  that is Prod-GG, or if it is not the gateway named by `DEV_GG_MAC`.
- Radio tests only run while Prod-GG is proven not to listen. Either it is off - its status topic on the
  broker says `offline` - or, with `PROD_GG_URL`, `PROD_GG_USER` and `PROD_GG_PASSWORD` in the bench
  file, the suite switches its radio off for the radio tests (`POST /rest/cc1101/radio`, an hour at a
  time, renewed while the tests run) and on again after the last one. It checks before every radio test
  that the radio still is off; Prod-GG switches it on again by itself when the time is up, so a run that
  dies does not leave it deaf. The radio status, that request and the MAC address - to make sure the
  address is Prod-GG - are all the suite ever asks of Prod-GG. Otherwise the radio tests are skipped; in
  a release run (`--profile=release`) that counts as a failure. The check also guards the simulator itself, so
  no fixture can send a frame while Prod-GG listens.
- A test restores every setting it changes.
- Tests only use made-up smoke detectors and alarm lines, never the IDs of a real installation. They add,
  change and delete single smoke detectors; they never replace the whole list.
- Before the first test the smoke detectors, alarm lines and settings of Dev-GG are saved to a file in
  `reports/backups/` (never committed - it holds real room names and serial numbers). After the last
  test - once Dev-GG answers again, should it have stopped (up to 10 minutes) - made-up test data and
  what Dev-GG left of it on the broker are removed, whatever of the saved configuration is missing is
  put back, and such a run counts as failed.
- Browser pages are closed before test data is deleted, and test data is deleted one item at a time.
- The suite publishes on the broker only below `gg-test/` (and discovery of gateways with made-up MAC
  addresses). Commands to Dev-GG's switches and buttons are sent by Home Assistant, as a user sends them.
  So are the two messages on Dev-GG's update install topic that must not start an update - one that is
  not the install command, one retained; the retained one is removed again in any case.
- The settings that hold passwords are never read by the suite. A made-up user is added on the Users
  page of the web interface, with a random password, and deleted again. A browser the suite drives is
  kept from fetching the WiFi settings where a page has no need for them (the PDF report).
- Requests that must be refused are built to change nothing should they be accepted: settings get a JSON
  array instead of an object. The factory reset and the start of a Signal Probe are never sent.
- On Windows the PC does not go to sleep while the suite runs.
- The last tests check that nothing was left behind or lost: on Dev-GG, on the broker, in Home Assistant.

With `DEV_GG_SERIAL_PORT` set, the serial log of Dev-GG is recorded for the whole run
(`reports/serial-*.log`, with a line per test). When Dev-GG stops answering during a run, that log is
the evidence of what it was doing. The port is opened without a reset; the upgrade stage pauses the
recording while it needs the port itself.

## GitHub's Limit of Requests

Without a login GitHub answers 60 requests an hour per public IP address, and the gateway asks GitHub on
every release check: once after each start, and whenever a page of an administrator loads. The bench
shares that hour with everything else behind the internet connection.

- The pages the suite opens get a made-up "up to date" for the release check of the header, so they do
  not ask GitHub - except in the tests that are about the release check.
- A test that needs GitHub's answer is not skipped when the limit is used up. The suite asks GitHub how
  many requests are left (that question is free) and, if there are too few, waits until the hour is
  over - up to an hour - and goes on. The run says so when it waits, and its summary names the minutes.
- A release check that fails for another reason fails the test.

## Known Faults

A fault of the firmware that is known but not fixed yet is pinned by a test marked
`xfail(strict=True)`, with the fault as its reason. The run stays green while the fault is there; once a
fix makes the test pass, the run fails until the mark is removed - so the list of known faults in the
summary is always true.

## The Radio Stage

The simulator sends frames of made-up radio modules on made-up alarm lines: status changes (alarm,
battery low, faults) and the radio link supervision of FM Pro X modules. Dev-GG receives them like
frames of a real installation. Every frame is checked before it is sent (`bench/simulator.py`):

- the alarm line is one of the made-up ones, the radio modules - also one a supervision report names -
  are made-up ones;
- only status changes, the line clock and the radio link supervision: commissioning and line tests are
  never sent.

The simulator gets back the blocks it had.

One test has Dev-GG itself transmit (`rf/test_gateway_transmits.py`): it sends line test start and
stop for made-up alarm lines and reads from the serial log of Dev-GG which line setting it sent them for -
once also before and after the simulator sent status changes of a made-up old module that tell another
rotary position than the one entered by hand.
Only made-up lines, only line test start and stop, and every start is followed by a stop - fire alarm
and commissioning are never sent. Without `DEV_GG_SERIAL_PORT` the test is skipped.

## Acoustic Readout

`ui/test_acoustic_readout.py` has the web interface read out smoke detectors over the microphone. The
browser of the test gets a WAV file as its microphone: the files of `tests/wav`, each a made-up smoke
detector with other values - healthy, battery low, drift, warranty flags, without a radio module, with an
old one. The web interface offers the readout only over HTTPS and the gateway speaks plain HTTP, so the
page is opened through an HTTPS address of the computer that runs the suite (`bench/tls.py`): it takes
the TLS off and passes everything on. Its certificate is made for the run and is valid for `localhost`
only.

Nothing is stored. The request that would save the smoke detector is answered by the test, which holds
what the page sent against what the file contains; any other request that would change something on
Dev-GG is cut off and counted.

## The Upgrade Stage

Some faults only show on an installation that has a past - a configuration written by an old release,
entities Home Assistant remembers. The upgrade stage gives the device under test such a past:

1. The complete flash of Dev-GG is saved over its serial port (`reports/backups/`).
2. Dev-GG gets the old release (`--upgrade-from`, default `1.4.0,1.5.0,1.6.0,1.7.0` - one for each format
   of the smoke detector file, v1.6.0 for the entity IDs it left in Home Assistant, and the release before
   the one under test; downloaded from the GitHub release once and kept in `reports/firmware/`) and
   a file system that only knows how to reach WiFi and the broker. Home Assistant discovery is switched
   on below `gg-test/` instead of `homeassistant/`, so Home Assistant never sees Dev-GG as an old release.
3. Made-up smoke detectors and an alarm line are created over the REST API of the old release, which
   writes them in its own file format.
4. The firmware under test is installed by an OTA upload, as a user does it. The tests check the migrated
   configuration and what the gateway publishes on its first connect.
5. That recording is published again for gateways with made-up MAC addresses, after Home Assistant was
   given three different pasts of such a gateway. In each of them the entity IDs must end up as Home
   Assistant builds them from device and entity name (`sensor.genius_gateway_<mac>_status`) - unchanged
   for a gateway that had them, repaired for one that v1.6.0 gave the IDs of v1.2.x.
6. The saved flash is written back. Dev-GG is exactly what it was.

v1.6.0 is no longer on GitHub: put `Genius-Gateway_<target>_1-6-0.bin` and its `.md5` into
`reports/firmware/` (the files are checked against each other).

`upgrade/test_github_update.py` has the firmware under test update itself from GitHub, as the Firmware
Update page starts it: asked for a file that is not there and for one that is no firmware, it has to say
so and go on as before; asked for a release (`--github-update-to`, default `1.7.0`), it has to download
it, report the progress, restart and run it. The release is older than the firmware under test, so this
is a downgrade - what is tested is the download and the installation. Then the saved flash is written
back.

Before the first write the suite checks that the chip on the serial port has the MAC address of Dev-GG.
If writing the flash back fails, the summary of the run names the file to write back by hand
(`esptool write-flash 0x0 <file>`).

`tests/test_ha_integration.py` is not part of the suite. It replaces the whole smoke detector list and
is meant for a gateway without real smoke detectors. Its cases that still apply to v1.6 are in
`device/test_device_fields.py`, with one made-up smoke detector at a time.

## Running

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r tests/regression/requirements.txt   # Linux/macOS: .venv/bin/python

cd tests/regression
python -m pytest test_guard.py test_snapshot.py test_api_reference.py \
    test_rx_task_logging.py test_github_limit.py                        # no hardware
python -m pytest -m "bench or device"      # against Dev-GG, no radio transmission
python -m pytest --profile=quick           # during development
python -m pytest --profile=release \
    --expect-version=1.6.1 --firmware-bin=<path to the .bin> \
    --junitxml=report.xml --html=report.html --self-contained-html
```

A `.md5` file beside the firmware file is uploaded before it in the upgrade stage, as a user does it. It has
to hold exactly the 32 characters of the MD5, no line end - the build writes it that way. The run checks the
file at its start and does not begin with another one.

| Profile | Runs | A stage that cannot run |
|---|---|---|
| `quick` | Everything but the radio stage, the upgrade stage and the test files marked `slow` - those that restart the gateway, change how it is connected, or simply take long. About 25 minutes | - |
| `full` (default) | Every stage. About two hours with the four start versions of the upgrade stage | is skipped |
| `release` | Every stage | fails: radio tests while Prod-GG listens, the upgrade stage without `--firmware-bin` or serial port |

No test is skipped because it does not apply: an upgrade test that holds for some start versions only says
so (`@pytest.mark.starts`) and is left out for the others. A skipped test in the report of a run is a test
that should have run.

`--release` is the same as `--profile=release`. The summary of a run names its profile.

Write the options of the suite with `=`: given as a separate word, a path would be taken for a test
directory.

The summary names the device, its firmware and the MD5 of the firmware file the run was made for - the
file that is released should be exactly that one.
