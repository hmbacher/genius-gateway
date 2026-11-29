"""The serial log of the device under test, recorded for the whole run.

When the device stops answering during a run, its log is the only evidence of what it was doing. The port is
opened with DTR and RTS low, so opening it does not reset the chip. Tests that need the port themselves
(esptool) pause the recording.
"""
import collections
import contextlib
import re
import threading
import time

import serial

_ANSI = re.compile(r"\x1b\[[0-9;]*m")


class SerialLog:
    available = True

    def __init__(self, port, path, baud=115200):
        self.port, self.path, self.baud = port, path, baud
        self._file = open(path, "a", encoding="utf-8")
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._closed = threading.Event()
        self._thread = threading.Thread(target=self._run, name="serial-log", daemon=True)
        self.lines = 0
        self._recent = collections.deque(maxlen=20000)  # (time, line) of the device, for tests to look at

    def start(self):
        self._thread.start()
        return self

    def note(self, text):
        """A line from the suite itself, to find one's way in the log."""
        self._write("## " + text)

    def _write(self, text):
        self._file.write("%s %s\n" % (time.strftime("%H:%M:%S"), text))
        self._file.flush()

    def _run(self):
        while not self._stop.is_set():
            if self._paused.is_set():
                self._closed.set()
                time.sleep(0.2)
                continue
            self._closed.clear()
            try:
                port = serial.Serial()
                port.port, port.baudrate, port.timeout = self.port, self.baud, 0.5
                port.dtr = False
                port.rts = False
                port.open()
            except serial.SerialException as e:
                self._write("## serial port not available: %s" % e)
                self._closed.set()
                time.sleep(5)
                continue
            buffer = b""
            try:
                while not (self._stop.is_set() or self._paused.is_set()):
                    chunk = port.read(4096)
                    if not chunk:
                        continue
                    buffer += chunk
                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)
                        text = _ANSI.sub("", line.decode("utf-8", "replace")).rstrip("\r")
                        if text.strip():
                            self._write(text[:8000])
                            self._recent.append((time.time(), text))
                            self.lines += 1
            except serial.SerialException as e:
                self._write("## serial port lost: %s" % e)
            finally:
                port.close()
                self._closed.set()

    def lines_since(self, since):
        """What the device logged since the time `since`."""
        return [text for at, text in list(self._recent) if at >= since]

    def wait_for(self, needle, since, timeout=20):
        """Wait until the device logged a line containing `needle` after `since`. Returns it, or None."""
        end = time.time() + timeout
        while True:
            hits = [text for text in self.lines_since(since) if needle in text]
            if hits or time.time() >= end:
                return hits[0] if hits else None
            time.sleep(0.2)

    @contextlib.contextmanager
    def paused(self, why):
        """Release the port for something else (esptool) and take it back afterwards."""
        self.note("recording paused: " + why)
        self._paused.set()
        self._closed.wait(10)
        try:
            yield
        finally:
            self._paused.clear()
            self.note("recording resumed")

    def stop(self):
        self._stop.set()
        self._thread.join(5)
        self._file.close()


class NoSerialLog:
    """Stands in when the bench has no serial port."""

    available = False
    path = None
    lines = 0

    def lines_since(self, since):
        return []

    def wait_for(self, needle, since, timeout=20):
        return None

    def note(self, text):
        pass

    @contextlib.contextmanager
    def paused(self, why):
        yield

    def stop(self):
        pass
