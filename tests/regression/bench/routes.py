"""The HTTP endpoints of the firmware, read from its source, and those of the HTTP reference.

Source: every `_server->on(path, method, ...)` and every `HttpEndpoint` (GET and POST on one path) in src/ and
lib/framework/, with the login check it is wrapped in. Reference: the overview tables of docs/api/http-api.md.
Both give {(method, path): "public" | "user" | "admin"}.
"""
import os
import re

from .env import REPO_ROOT

SOURCE_DIRS = ("src", os.path.join("lib", "framework"))
REFERENCE = os.path.join(REPO_ROOT, "docs", "api", "http-api.md")

PREDICATES = {"NONE_REQUIRED": "public", "IS_AUTHENTICATED": "user", "IS_ADMIN": "admin"}
# Handlers that check the login themselves instead of being wrapped in a check
CHECKED_INSIDE = {
    ("POST", "/rest/uploadFirmware"): "admin",  # UploadFirmwareService::handleUpload
    ("GET", "/rest/verifyAuthorization"): "user",  # answers 401 without a valid token
    ("POST", "/rest/signIn"): "public",
}

_DEFINE = re.compile(r"^\s*#define\s+(\w+)\s+(.*?)\s*(?://.*)?$", re.M)
_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|(\w+)')


def _sources():
    for top in SOURCE_DIRS:
        for folder, _, files in os.walk(os.path.join(REPO_ROOT, top)):
            for name in files:
                if name.endswith((".cpp", ".h")):
                    with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                        yield f.read()


def _strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def _balanced(text, start):
    """The text inside the parenthesis that opens at text[start]."""
    depth, i, quote = 0, start, None
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1:i]
        i += 1
    raise ValueError("unbalanced parenthesis")


def _arguments(inner):
    args, depth, current, quote = [], 0, "", None
    for i, c in enumerate(inner):
        if quote:
            current += c
            if c == quote and inner[i - 1] != "\\":
                quote = None
            continue
        if c in "\"'":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and depth == 0:
            args.append(current.strip())
            current = ""
            continue
        current += c
    args.append(current.strip())
    return args


class Source:
    def __init__(self):
        texts = [_strip_comments(t) for t in _sources()]
        self._defines = {}
        for text in texts:
            for name, value in _DEFINE.findall(text):
                self._defines.setdefault(name, value)
        self.texts = texts

    def resolve(self, expression, depth=0):
        """The string a path expression stands for (macros and string literals), None if it is no constant."""
        out = ""
        for literal, name in _TOKEN.findall(expression):
            if name:
                if name not in self._defines or depth > 5:
                    return None
                part = self.resolve(self._defines[name], depth + 1)
                if part is None:
                    return None
                out += part
            else:
                out += literal
        return out or None

    def routes(self):
        found = {}
        for text in self.texts:
            for m in re.finditer(r"->on\s*\(", text):
                args = _arguments(_balanced(text, m.end() - 1))
                path = self.resolve(args[0])
                if not path or not path.startswith("/rest/") or len(args) < 3:
                    continue
                method = args[1].replace("HTTP_", "")
                if method == "OPTIONS":
                    continue
                checks = re.findall(r"AuthenticationPredicates::(\w+)", ",".join(args[2:]))
                auth = CHECKED_INSIDE.get((method, path)) or (PREDICATES[checks[-1]] if checks else "public")
                found[(method, path)] = auth
            for m in re.finditer(r"_httpEndpoint\s*\(", text):
                args = _arguments(_balanced(text, m.end() - 1))
                if len(args) < 6:
                    continue
                path = self.resolve(args[4])
                if not path:
                    continue
                checks = [re.search(r"AuthenticationPredicates::(\w+)", a) for a in args[6:8]]
                checks = [PREDICATES[c.group(1)] for c in checks if c]
                write = checks[0] if checks else "admin"
                found[("GET", path)] = checks[1] if len(checks) > 1 else write
                found[("POST", path)] = write
        return found


def reference():
    """{(method, path): auth} of the overview tables of the HTTP reference."""
    found = {}
    with open(REFERENCE, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"\|\s*`(/rest/[^`]+)`\s*\|\s*([A-Z, ]+)\|\s*([^|]+)\|", line)
            if not m:
                continue
            mark = m.group(3)
            auth = "public" if "✅" in mark else "admin" if "\U0001f6e1" in mark else "user" if "\U0001f512" in mark \
                else None
            for method in (x.strip() for x in m.group(2).split(",")):
                found[(method, m.group(1))] = auth
    return found
