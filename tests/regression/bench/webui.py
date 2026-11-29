"""The web interface of a gateway in a headless browser (Playwright)."""
import re

# The session token appears in WebSocket URLs and with them in browser errors - it must not reach a report.
_TOKEN = re.compile(r"(access_token=)[^&\s'\"]+")

CARDS = "button[aria-label^='Open ']"                             # overview: one card per smoke detector
ROWS = "button[aria-label='Show activity log']:visible"           # smoke detector list: one row per detector
GROUP_TOGGLE = "button[aria-label='Group smoke detectors by alarm line']"
DIALOG = "[role=dialog]"


def redact(text):
    return _TOKEN.sub(r"\1***", text)


class WebUi:
    """Opens signed-in pages of one gateway and collects their page errors."""

    def __init__(self, browser, base_url):
        self.browser, self.base = browser, base_url.rstrip("/")
        self.errors = []
        self._contexts = []

    def sign_in(self, username, password, width=1280, height=1500):
        context = self.browser.new_context(viewport={"width": width, "height": height})
        self._contexts.append(context)
        page = context.new_page()
        page.on("pageerror", lambda e: self.errors.append(redact(e.message)[:300]))
        page.goto(self.base + "/", wait_until="domcontentloaded")
        page.wait_for_selector("input[type=password]", timeout=60000)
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
