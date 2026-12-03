"""Access data of the test bench, read from a file that is never committed.

The file is a plain KEY=VALUE list (see README.md). It is looked up in this order:
the --bench-env option, the environment variable GG_TEST_ENV, `.gg-test.env` in the repository root.
"""
import io
import os

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
SECRET_MARKERS = ("PASSWORD", "TOKEN", "SECRET")


class Secret(str):
    """A password or token: a str whose repr never shows it. A failing test prints the arguments of every
    function in its traceback - a plain str passed on as an argument would end up in the report."""

    def __repr__(self):
        return "'***'"


class BenchEnv(dict):
    """The bench settings. Printing it never shows a secret, nor does a secret value taken from it."""

    def __init__(self, path):
        super().__init__()
        self.path = path
        for line in io.open(path, encoding="utf-8-sig"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip().strip('"').strip("'")
            self[key] = Secret(value) if any(m in key for m in SECRET_MARKERS) else value

    def first(self, *keys, default=""):
        """Value of the first key that is set - new names first, older names as fallback."""
        for key in keys:
            if self.get(key):
                return self[key]
        return default

    def url(self, *keys):
        return self.first(*keys).rstrip("/")

    def __repr__(self):
        shown = {k: ("<set>" if any(m in k for m in SECRET_MARKERS) else v) for k, v in self.items()}
        return "BenchEnv(%r)" % shown

    __str__ = __repr__


def find_env_file(option=None):
    for candidate in (option, os.environ.get("GG_TEST_ENV"), os.path.join(REPO_ROOT, ".gg-test.env")):
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def normalize_mac(mac):
    """'1A:2B:3C:4D:5E:6F' -> '1a2b3c4d5e6f'"""
    return "".join(ch for ch in (mac or "").lower() if ch in "0123456789abcdef")
