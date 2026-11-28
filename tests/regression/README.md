# Regression Suite

Tests that run against a real Genius Gateway before a release. They are written with
[pytest](https://docs.pytest.org) and talk to the gateway the way its users do: REST, WebSocket, MQTT,
Home Assistant and the web interface.

## Stages

| Marker | What it checks | Needs |
|---|---|---|
| `bench` | The bench itself: the device under test is the right one, it is online, the safety rules | Dev-GG, broker |
| `device` | REST, WebSocket and MQTT behaviour | Dev-GG, broker |
| `ha` | Entities and states in Home Assistant | Home Assistant on the same broker |
| `rf` | Radio behaviour end to end, with packets sent by a simulator | Simulator, Prod-GG switched off |
| `ui` | The web interface in a browser | Dev-GG |
| `upgrade` | Upgrade paths: configuration migration, Home Assistant registry across versions | Dev-GG, Home Assistant |

`test_guard.py` needs no hardware at all.

## The Bench

- **Dev-GG** - the gateway under test. The suite changes its settings, adds and deletes smoke detectors
  and restarts it. Use a gateway that is not in productive use.
- **Prod-GG** - a gateway in productive use that shares the broker or the radio range. The suite never
  talks to it, and it refuses to transmit while Prod-GG is on.
- An MQTT broker, and for the `ha` and `upgrade` stages a Home Assistant connected to it.

The access data live in a file that is never committed, a plain `KEY=VALUE` list:

```ini
DEV_GG_URL=http://<address of Dev-GG>
DEV_GG_USER=<administrator>
DEV_GG_PASSWORD=<password>
DEV_GG_MAC=<MAC address of Dev-GG, 12 hex digits>
PROD_GG_MAC=<MAC address of Prod-GG, 12 hex digits>
MQTT_HOST=<broker>
MQTT_PORT=1883
MQTT_USER=<user>
MQTT_PASSWORD=<password>
```

The file is looked up as `--bench-env <file>`, then `$GG_TEST_ENV`, then `.gg-test.env` in the
repository root. The non-admin user is the factory guest from `factory_settings.ini`.

## Safety Rules

They are enforced in code (`bench/guard.py`), not left to the person who starts a run:

- Before the first test the suite reads the MAC address of the gateway behind `DEV_GG_URL`. It stops if
  that is Prod-GG, or if it is not the gateway named by `DEV_GG_MAC`.
- Radio tests only run while Prod-GG is proven to be off - its status topic on the broker says
  `offline`. Otherwise they are skipped; in a release run (`--release`) that counts as a failure.
- A test restores every setting it changes.
- Tests only use made-up smoke detectors and alarm lines, never the IDs of a real installation. They add,
  change and delete single smoke detectors; they never replace the whole list.
- Before the first test the smoke detectors, alarm lines and settings of Dev-GG are saved to a file in
  `reports/backups/` (never committed - it holds real room names and serial numbers). After the last
  test, whatever of them is missing is put back, and the run counts as failed.
- The last tests check that nothing was left behind or lost: on Dev-GG, on the broker, in Home Assistant.

`tests/test_ha_integration.py` is not part of the suite. It replaces the whole smoke detector list and
is meant for a gateway without real smoke detectors.

## Running

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r tests/regression/requirements.txt   # Linux/macOS: .venv/bin/python

cd tests/regression
python -m pytest test_guard.py             # no hardware
python -m pytest -m "bench or device"      # against Dev-GG, no radio transmission
python -m pytest --release \
    --expect-version=1.6.1 --firmware-bin=<path to the .bin> \
    --junitxml=report.xml --html=report.html --self-contained-html
```

Write the options of the suite with `=`: given as a separate word, a path would be taken for a test
directory.

The summary names the device, its firmware and the MD5 of the firmware file the run was made for - the
file that is released should be exactly that one.
