"""Stealth browser fallback for Bypass mode.

CloakBrowser is a stealth Chromium that passes bot-detection tests, and the
NopeCHA extension (loaded at launch) solves CAPTCHAs in place. When Firecrawl
hits a bot wall, Bypass mode routes the page through this browser instead of
giving up.

The browser is a lazily launched, process-wide singleton: one Chromium serves
every bypass crawl, guarded by a lock because Playwright's sync API is not
thread-safe.
"""

from __future__ import annotations

import atexit
import threading
import time
from pathlib import Path
from typing import Any


def _project_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "config" / "sources.yaml").exists():
        return cwd
    return Path(__file__).resolve().parent.parent


NOPECHA_MANIFEST = _project_root() / "data" / "nopecha-extension" / "manifest.json"

CHALLENGE_WAIT_SECONDS = 8.0
POLL_INTERVAL = 1.0
BODY_TEXT_LIMIT = 60_000

# Lazy-loaded grids (Zillow search cards and friends) only render their
# content once the user scrolls near it. Scrolling the page in steps before
# capture forces those cards into the DOM so photos and links are present.
LAZY_SCROLL_STEPS = 8
LAZY_SCROLL_PAUSE = 0.3

JS_SCROLL_STEP = """() => {
  const step = Math.max(window.innerHeight, 400);
  window.scrollBy(0, step);
  return document.body ? document.body.scrollHeight : 0;
}"""

JS_ANCHORS = """() => Array.from(document.querySelectorAll("a[href], img[src]"))
  .map((el) => ({
    href: el.href || el.src || "",
    text: (el.textContent || "").trim().slice(0, 200),
    image: el.tagName === "IMG",
  }))
  .filter((row) => row.href.startsWith("http"))"""

JS_BODY = "() => (document.body ? document.body.innerText : \"\")"

JS_STEALTH = """() => {
  Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
  window.chrome = window.chrome || {runtime: {}, app: {isInstalled: false}};
  Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
  Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
  Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 8});
  Object.defineProperty(navigator, 'deviceMemory', {get: () => 8});
  const origQuery = window.navigator.permissions && navigator.permissions.query;
  if (origQuery) {
    navigator.permissions.query = (params) =>
      params && params.name === 'notifications'
        ? Promise.resolve({state: 'prompt'})
        : origQuery(params);
  }
}"""

CHALLENGE_WORDS = (
    "just a moment",
    "checking your browser",
    "captcha",
    "are you a robot",
    "verify you are human",
)


def _looks_like_challenge(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in CHALLENGE_WORDS)


def _scroll_to_load_lazy(page: Any) -> None:
    """Scroll down the page in steps so lazy-loaded content renders."""
    try:
        for _ in range(LAZY_SCROLL_STEPS):
            page.evaluate(JS_SCROLL_STEP)
            time.sleep(LAZY_SCROLL_PAUSE)
        page.evaluate("() => window.scrollTo(0, 0)")
        time.sleep(LAZY_SCROLL_PAUSE)
    except Exception:
        # Scrolling is best-effort; a stuck page still gets captured.
        pass


def _to_markdown(body_text: str, anchors: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for anchor in anchors:
        href = str(anchor.get("href") or "")
        if not href:
            continue
        text = str(anchor.get("text") or "").strip()
        if anchor.get("image"):
            lines.append(f"![]({href})")
        elif text:
            lines.append(f"[{text}]({href})")
        else:
            lines.append(href)
    return f"{body_text[:BODY_TEXT_LIMIT]}\n\n" + "\n".join(lines)


class StealthBrowser:
    """Lazily launched CloakBrowser with the NopeCHA CAPTCHA extension.

    Falls back to plain Playwright Chromium when CloakBrowser has no license
    key, so Bypass mode still works (just with weaker stealth).
    """

    def __init__(self, headless: bool = True) -> None:
        self._headless = headless
        self._lock = threading.Lock()
        self._browser: Any = None
        self._page: Any = None
        self._playwright: Any = None
        self.failed = False
        self.error = ""

    def unavailable_reason(self) -> str:
        return self.error or "stealth browser unavailable"

    @property
    def available(self) -> bool:
        return self._browser is not None

    def ensure(self) -> bool:
        """Launch CloakBrowser on first use. Returns False when unavailable."""
        with self._lock:
            if self._browser is not None:
                return True
            if self.failed:
                return False
            try:
                self._browser = self._launch_cloak()
                self._page = self._browser.new_page()
                atexit.register(self.close)
                return True
            except Exception as cloak_exc:
                try:
                    self._browser = self._launch_playwright()
                    self._page = self._browser.new_page()
                    try:
                        self._page.add_init_script(JS_STEALTH)
                    except Exception:
                        pass
                    atexit.register(self.close)
                    self.error = f"{self.error} (using Playwright Chromium: {cloak_exc})"
                    return True
                except Exception as exc:
                    self.failed = True
                    self.error = f"stealth browser failed to launch: {exc}"
                    return False

    def _launch_cloak(self) -> Any:
        from cloakbrowser import launch

        extension_paths = None
        if NOPECHA_MANIFEST.exists():
            extension_paths = [str(NOPECHA_MANIFEST.parent)]
        return launch(headless=self._headless, extension_paths=extension_paths)

    def _launch_playwright(self) -> Any:
        """License-free fallback: Chromium via Playwright.

        Prefers the installed Google Chrome (channel="chrome") — its
        fingerprint is far harder to distinguish than bundled Chromium —
        and masks the automation tells Playwright leaks by default.
        """
        from playwright.sync_api import sync_playwright

        playwright = sync_playwright().start()
        self._playwright = playwright
        args = [
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--disable-dev-shm-usage",
            "--disable-infobars",
            "--window-size=1440,900",
        ]
        for kwargs in ({"channel": "chrome", "args": args}, {"args": args}):
            try:
                return playwright.chromium.launch(headless=self._headless, **kwargs)
            except Exception:
                continue
        raise RuntimeError("Playwright Chromium could not launch")

    def scrape(self, url: str, timeout_ms: int = 30_000) -> dict[str, Any]:
        """Render one page and return a Firecrawl-shaped document."""
        if not self.ensure():
            raise RuntimeError(self.unavailable_reason())
        with self._lock:
            page = self._page
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            status = getattr(response, "status", None) or 200
            deadline = time.monotonic() + CHALLENGE_WAIT_SECONDS
            body = ""
            while True:
                body = str(page.evaluate(JS_BODY) or "")
                if not _looks_like_challenge(body) or time.monotonic() >= deadline:
                    break
                time.sleep(POLL_INTERVAL)
            _scroll_to_load_lazy(page)
            # The body captured before scrolling predates the lazy-loaded
            # cards; re-read it so their text (beds, sqft, prices) is kept.
            body = str(page.evaluate(JS_BODY) or body)
            title = str(page.title() or "")
            html = str(page.content() or "")
            anchors = list(page.evaluate(JS_ANCHORS) or [])
        links = [str(row.get("href")) for row in anchors if row.get("href")]
        return {
            "markdown": _to_markdown(body, anchors),
            "html": html,
            "links": links,
            "metadata": {
                "title": title,
                "url": str(page.url or url),
                "sourceURL": url,
                "statusCode": status,
                "status_code": status,
            },
        }

    def close(self) -> None:
        with self._lock:
            browser = self._browser
            self._browser = None
            self._page = None
            playwright = self._playwright
            self._playwright = None
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        if playwright is not None:
            try:
                playwright.stop()
            except Exception:
                pass


_SHARED: StealthBrowser | None = None
_SHARED_LOCK = threading.Lock()


def shared_stealth_browser(headless: bool = True) -> StealthBrowser:
    """Process-wide stealth browser shared by every bypass crawl."""
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            _SHARED = StealthBrowser(headless=headless)
        return _SHARED
