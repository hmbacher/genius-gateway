"""The release check of the gateway against GitHub.

GitHub answers 60 requests per hour and public IP without a login, and the gateway asks it on every call of
/rest/github-release (the web interface calls it on every page load of an administrator). The gateways, the
browsers and the suite on one network share that limit.
"""
import pytest

NOT_REACHED = "the gateway could not query GitHub"


def release(gg, all_releases=False):
    """The answer of /rest/github-release; skips the test - with the reason the gateway gives - if the
    gateway could not query GitHub."""
    r = gg.get("/rest/github-release" + ("?all=true" if all_releases else ""), timeout=30)
    if r.get("success") is False:
        pytest.skip("%s: %s" % (NOT_REACHED, r.get("error_code") or r.get("error")))
    return r
