"""The flash of the device under test over its serial port: partition table, file system image, backup.

Uses esptool (ROM bootloader) and littlefs-python. Every access halts the firmware; the device restarts
afterwards. Nothing here talks to the running firmware.
"""
import struct
import subprocess
import sys

PARTITION_TABLE_OFFSET = 0x8000
PARTITION_TABLE_SIZE = 0xC00
_ENTRY = struct.Struct("<2sBBII16sI")
_MAGIC = b"\xaa\x50"
BLOCK_SIZE = 4096

TYPE_APP, TYPE_DATA = 0, 1
SUBTYPE_OTADATA, SUBTYPE_SPIFFS, SUBTYPE_LITTLEFS = 0x00, 0x82, 0x83


class Partition:
    def __init__(self, name, type_, subtype, offset, size):
        self.name, self.type, self.subtype, self.offset, self.size = name, type_, subtype, offset, size

    def __repr__(self):
        return "Partition(%s, type %d/0x%02x, 0x%x + 0x%x)" % (self.name, self.type, self.subtype, self.offset, self.size)


def parse_partition_table(data):
    """The partitions of a binary ESP-IDF partition table."""
    partitions = []
    for pos in range(0, len(data) - _ENTRY.size + 1, _ENTRY.size):
        magic, type_, subtype, offset, size, name, _flags = _ENTRY.unpack_from(data, pos)
        if magic != _MAGIC:
            break
        partitions.append(Partition(name.rstrip(b"\0").decode(), type_, subtype, offset, size))
    return partitions


def filesystem_partition(partitions):
    for p in partitions:
        if p.type == TYPE_DATA and p.subtype in (SUBTYPE_SPIFFS, SUBTYPE_LITTLEFS):
            return p
    raise LookupError("no file system partition in the partition table")


class FileSystemImage:
    """A LittleFS image in memory: read, add and delete files."""

    def __init__(self, data):
        from littlefs import LittleFS
        self._fs = LittleFS(block_size=BLOCK_SIZE, block_count=len(data) // BLOCK_SIZE, mount=False)
        self._fs.context.buffer = bytearray(data)
        self._fs.mount()

    def files(self, path="/"):
        """Every file below `path`: {path: size}."""
        found = {}
        for entry in self._fs.scandir(path):
            full = path.rstrip("/") + "/" + entry.name
            if entry.type == 2:
                found.update(self.files(full))
            else:
                found[full] = entry.size
        return found

    def read(self, path):
        with self._fs.open(path, "rb") as f:
            return f.read()

    def write(self, path, data):
        self._fs.makedirs(path.rsplit("/", 1)[0] or "/", exist_ok=True)
        with self._fs.open(path, "wb") as f:
            f.write(data)

    def delete(self, path):
        self._fs.remove(path)

    def data(self):
        return bytes(self._fs.context.buffer)


class SerialFlash:
    """esptool on the serial port of the device under test."""

    def __init__(self, port, baud=921600):
        self.port, self.baud = port, baud

    def _esptool(self, *arguments, after="hard-reset"):
        command = [sys.executable, "-m", "esptool", "--port", self.port, "--baud", str(self.baud),
                   "--before", "default-reset", "--after", after] + [str(a) for a in arguments]
        done = subprocess.run(command, capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError("esptool %s failed:\n%s" % (arguments[0], (done.stdout + done.stderr)[-1500:]))
        return done.stdout

    def read(self, offset, size, path, after="hard-reset"):
        self._esptool("read-flash", hex(offset), hex(size), path, after=after)

    def write(self, offset, path, after="hard-reset"):
        """Write a file to the flash. The flash settings in a bootloader header are left as they are;
        esptool verifies what it wrote."""
        self._esptool("write-flash", "--flash-mode", "keep", "--flash-freq", "keep", "--flash-size", "keep",
                      hex(offset), path, after=after)

    def mac(self):
        """MAC address of the chip on this port, 12 lowercase hex digits."""
        out = self._esptool("read-mac")
        for line in out.splitlines():
            if line.strip().upper().startswith("MAC:"):
                return line.split(":", 1)[1].strip().replace(":", "").lower()
        raise RuntimeError("esptool did not report a MAC address:\n" + out[-500:])

    def flash_size(self):
        """Size of the flash chip in bytes."""
        out = self._esptool("flash-id")
        for line in out.splitlines():
            if "flash size" in line.lower():
                value = line.split(":")[1].strip().upper()
                return int(value[:-2]) * (1024 * 1024 if value.endswith("MB") else 1024)
        raise RuntimeError("esptool did not report the flash size:\n" + out[-500:])
