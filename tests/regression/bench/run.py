"""What a run was made against, and where it keeps its files."""
import os
import sys
import time

# Shown in the summary of the run and written to the JUnit report.
RUN_INFO = {}

_capture = []  # pytest's capture manager, noted when the run starts


def shown_at_once(capture_manager):
    """Called once by the run: say() then goes around pytest's capture."""
    _capture[:] = [capture_manager]


def say(text):
    """A line for whoever watches the run, shown at once - pytest keeps the output of a test back until it
    is through, and a run that waits for an hour must not look like one that hangs."""
    line = "\n[%s] %s\n" % (time.strftime("%H:%M:%S"), text)
    manager = _capture[0] if _capture else None
    if manager is None:
        sys.stderr.write(line)
        sys.stderr.flush()
        return
    with manager.global_and_fixture_disabled():
        sys.stderr.write(line)
        sys.stderr.flush()

REPORTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "reports"))
# Backups of the device under test: real room names, serial numbers and passwords - never committed.
BACKUP_DIR = os.path.join(REPORTS_DIR, "backups")
# Firmware files of old releases, downloaded once.
FIRMWARE_DIR = os.path.join(REPORTS_DIR, "firmware")
