"""The web interface of a gateway in a headless browser (Playwright)."""
import re
import sys
import time

# The session token appears in WebSocket URLs and with them in browser errors - it must not reach a report.
_TOKEN = re.compile(r"(access_token=)[^&\s'\"]+")

CARDS = "button[aria-label^='Open ']"                             # overview: one card per smoke detector
ROWS = "button[aria-label='Show activity log']:visible"           # smoke detector list: one row per detector
GROUP_TOGGLE = "button[aria-label='Group smoke detectors by alarm line']"
DIALOG = "[role=dialog]"


# Click the visible button with this label in the smallest element around it that shows this text (the row of
# an alarm line: its ID). page.evaluate(CLICK_IN_ROW, [text, label]) returns whether there was one.
CLICK_IN_ROW = """([id, label]) => {
    let best = null, bestDepth = 99;
    for (const b of document.querySelectorAll("button[aria-label='" + label + "']")) {
        if (!b.offsetParent) continue;
        let row = b, depth = 0;
        while (row && !(row.innerText || '').includes(String(id))) { row = row.parentElement; depth++; }
        if (row && depth < bestDepth) { best = b; bestDepth = depth; }
    }
    if (best) best.click();
    return !!best;
}"""


def redact(text):
    return _TOKEN.sub(r"\1***", text)


def made_up_release_check(route, version="0.0.0", target=""):
    """Answer the release check of a page with "up to date" instead of letting the gateway ask GitHub."""
    if "all=true" in route.request.url:
        return route.fulfill(json={"build_target": target, "releases": []})
    route.fulfill(json={"success": True, "tag_name": version, "version": version, "download_url": "",
                        "current_version": version, "build_target": target, "update_available": False})


class WebUi:
    """Opens signed-in pages of one gateway and collects their page errors.

    The header asks the gateway for the latest release on every page load of an administrator, and the gateway
    asks GitHub - which answers 60 requests an hour for everything behind one internet connection. The pages
    opened here get a made-up "up to date" instead, so the suite does not use that hour up; a test that is
    about the release check sets `real_release_check` for its page loads."""

    def __init__(self, browser, base_url, firmware=None):
        self.browser, self.base = browser, base_url.rstrip("/")
        self.errors = []
        self.failed_requests = []  # the last requests of the pages that did not get an answer, for a failure message
        self._contexts = []
        self.real_release_check = False
        self._firmware = firmware or {}

    def _release_check(self, route):
        if self.real_release_check:
            return route.continue_()
        made_up_release_check(route, self._firmware.get("firmware_version", "0.0.0"),
                              self._firmware.get("build_target", ""))

    def _request_failed(self, request):
        self.failed_requests.append("%s %s %s: %s" % (time.strftime("%H:%M:%S"), request.method,
                                                      redact(request.url)[-70:], request.failure))
        del self.failed_requests[:-30]

    def sign_in(self, username, password, width=1280, height=1500):
        context = self.browser.new_context(viewport={"width": width, "height": height})
        context.route("**/rest/github-release*", self._release_check)
        self._contexts.append(context)
        page = context.new_page()
        page.on("pageerror", lambda e: self.errors.append(redact(e.message)[:300]))
        # A page whose browser process died leaves the next call waiting without an end: say so at once
        page.on("crash", lambda *_: print("\nPAGE CRASHED at %s" % page.url, file=sys.stderr, flush=True))
        page.on("requestfailed", self._request_failed)
        page.goto(self.base + "/", wait_until="domcontentloaded")
        try:
            page.wait_for_selector("input[type=password]", timeout=60000)
        except Exception:
            # The login did not come up: the web application was not loaded. Say which requests failed.
            print("\nLOGIN PAGE DID NOT COME UP. Requests without an answer:\n  %s"
                  % "\n  ".join(self.failed_requests[-10:]), file=sys.stderr, flush=True)
            raise
        page.locator("input#user").fill(username)
        page.locator("input#pwd").fill(password)
        page.get_by_role("button", name="Login").click()
        # the overview is there: a card per smoke detector, or the note that there are none yet
        page.wait_for_selector("[data-condition], .alert:has-text('No Genius devices set up yet')", timeout=60000)
        page.wait_for_timeout(2500)
        return page

    def goto(self, page, path, selector, settle=2500):
        """Open a page of the interface and wait for `selector` (attached; the pages render a desktop
        and a phone variant, one of them hidden)."""
        page.goto(self.base + path, wait_until="domcontentloaded")
        page.wait_for_selector(selector, timeout=60000, state="attached")
        page.wait_for_timeout(settle)

    def close(self):
        for context in self._contexts:
            context.close()
        self._contexts = []


def group_headings(page):
    """Headings of the alarm line groups: [{key: line ID (0 = unknown), text}]."""
    return page.evaluate("""() => [...document.querySelectorAll('[data-line]')].map(h => (
        { key: Number(h.dataset.line), text: h.innerText.replace(/\\s+/g, ' ').trim() }))""")


def dialog_text(page):
    return " ".join(page.locator(DIALOG).inner_text().split())
