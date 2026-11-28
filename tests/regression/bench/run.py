"""What a run was made against, and where it keeps its files."""
import os

# Shown in the summary of the run and written to the JUnit report.
RUN_INFO = {}

REPORTS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "reports"))
# Backups of the device under test: real room names, serial numbers and passwords - never committed.
BACKUP_DIR = os.path.join(REPORTS_DIR, "backups")
# Firmware files of old releases, downloaded once.
FIRMWARE_DIR = os.path.join(REPORTS_DIR, "firmware")
