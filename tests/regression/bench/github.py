"""The release check of the gateway against GitHub - and GitHub's limit of requests.

Without a login GitHub answers 60 requests an hour per public IP address. The gateway asks it on every call of
/rest/github-release and once after every start; the bench, the gateways and whatever else is behind the
internet connection share that hour. A test that needs GitHub's answer is never skipped for it: the suite waits
until the hour is over - up to an hour - and goes on. To keep that rare, the pages of the suite do not ask at
all unless a test is about the release check (bench/webui.py).
"""
import time

import pytest
import requests

from .run import RUN_INFO, say

LIMIT_URL = "https://api.github.com/rate_limit"  # asking for the limit does not count against it
WAITED = "waited for GitHub"


def budget():
    """(requests GitHub still answers this hour, Unix time the hour ends) for the address the bench shares with
    the gateway. None if GitHub cannot be asked from here."""
    try:
        r = requests.get(LIMIT_URL, timeout=15)
        core = r.json()["resources"]["core"]
        return int(core["remaining"]), int(core["reset"])
    except (requests.RequestException, ValueError, KeyError):
        return None


def _wait_until(when, why):
    """Sleep until the Unix time `when` (at most 65 minutes) and say so - in the run, and in its summary."""
    seconds = min(max(when - time.time(), 0) + 10, 65 * 60)
    say("%s: the run goes on at %s (in %.0f min)" % (
        why, time.strftime("%H:%M", time.localtime(time.time() + seconds)), seconds / 60))
    RUN_INFO[WAITED] = "%.0f min in all, GitHub's limit of requests was used up" % (
        float(RUN_INFO.get(WAITED, "0").split()[0]) + seconds / 60)
    time.sleep(seconds)


def wait_for_budget(needed=3):
    """Make sure GitHub answers at least `needed` more requests: if not, wait until its hour is over."""
    left = budget()
    if left is not None and left[0] < needed:
        _wait_until(left[1], "GitHub answers only %d more requests this hour" % left[0])


def release(gg, all_releases=False):
    """The answer of /rest/github-release. A used-up limit is waited out; any other failure fails the test -
    with the reason the gateway gives."""
    r = {}
    for _ in range(3):
        wait_for_budget()
        r = gg.get("/rest/github-release" + ("?all=true" if all_releases else ""), timeout=40)
        if r.get("success") is not False:
            return r
        if r.get("error_code") != "rate_limited":
            break
        # the gateway met the limit although the bench saw requests left: wait for the time GitHub named
        _wait_until(r.get("retry_at") or time.time() + 15 * 60, "the gateway met GitHub's limit of requests")
    pytest.fail("the gateway could not query GitHub: %s - %s" % (r.get("error_code"), r.get("error")), pytrace=False)
