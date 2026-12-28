"""Crawl public listing/search pages and collect item URLs."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
from concurrent.futures import ThreadPoolExecutor
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse

import httpx
from firecrawl import Firecrawl

from crawler.cli import (
    DEFAULT_SOURCES,
    SAFE_ID,
    _doc_to_dict,
    _load_sources,
    _metadata,
    cmd_health,
)
from crawler.browser import shared_stealth_browser
from crawler.client import looks_engine_down, make_client, restart_local_engine
from crawler.types import fallback_kind
from crawler.extract import (
    MARKDOWN_LINK,
    align_listing_fields,
    collect_page_contacts,
    document_title,
    extract_contacts,
    extract_linkedin,
    extract_listing_image,
    extract_listings,
    extract_videos,
    flatten_links,
    humanize_slug,
    is_cta_title,
    listing_from_page,
    listing_id,
    matches_any,
    merge_listing_fields,
    normalize_title_text,
    normalize_url,
    useful_title,
)
from crawler.store import crawled_key, load_crawled_urls, new_run_dir, remember_crawled_urls, write_json

EventFn = Callable[[dict[str, Any]], None]
StopFn = Callable[[], bool]


class CrawlStopped(Exception):
    """Raised when the user stops a crawl during a blocking engine call."""


IDLE_HEARTBEAT_SECONDS = 20.0


def run_interruptible(
    fn: Callable[[], Any],
    should_stop: StopFn | None = None,
    idle_note: Callable[[float], None] | None = None,
) -> Any:
    """Run fn on a worker thread so a slow page can still be interrupted.

    idle_note, when given, fires every IDLE_HEARTBEAT_SECONDS with the
    elapsed time so callers can emit a heartbeat and the UI proves the
    crawl is alive while one heavy page loads.
    """
    if should_stop and should_stop():
        raise CrawlStopped()
    box: dict[str, Any] = {}

    def worker() -> None:
        try:
            box["value"] = fn()
        except Exception as exc:  # noqa: BLE001
            box["error"] = exc

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    started = time.monotonic()
    last_note = started
    while thread.is_alive():
        if should_stop and should_stop():
            raise CrawlStopped()
        thread.join(0.2)
        if idle_note is not None:
            now = time.monotonic()
            if now - last_note >= IDLE_HEARTBEAT_SECONDS:
                last_note = now
                try:
                    idle_note(now - started)
                except Exception:  # noqa: BLE001
                    pass
    if "error" in box:
        raise box["error"]
    return box.get("value")

GENERIC_LISTING_PATTERNS = [
    r"/preview/",
    r"/details/",
    r"/item/",
    r"/listing/",
    r"/listings/",
    r"/opp/",
    r"/homedetails/",
    r"/property/",
    r"/properties/",
    r"/auction/",
    r"/auctions/preview/",
    r"/bid/",
    r"/rfp/",
    r"/solicitation/",
    r"caseNumber=",
    r"bidId=",
]
PRODUCT_PATTERNS = [
    r"/product/",
    r"/products/",
    r"/item/",
    r"/p/",
    r"/dp/",
    r"/gp/product/",
    r"/shop/",
]
SERVICE_PATTERNS = [
    r"/[^/?#]*service",
    r"/[^/?#]*tool",
    r"/[^/?#]*solution",
    r"/[^/?#]*offering",
    r"/[^/?#]*catalog",
    r"/[^/?#]*item",
    r"/[^/?#]*product",
]
ASSET_SUFFIXES = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".bmp",
    ".css",
    ".js",
    ".mjs",
    ".map",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp4",
    ".webm",
    ".mp3",
    ".wav",
    ".zip",
    ".dmg",
    ".pkg",
    ".exe",
    ".msi",
    ".apk",
)
RFP_PATTERNS = [
    r"/opp/",
    r"/rfp/",
    r"/rfq/",
    r"/bid/",
    r"/solicitation/",
    r"/tender/",
    r"bidId=",
]
SKIP_PATH_BITS = (
    "/login",
    "/signin",
    "/register",
    "/account",
    "/cart",
    "/privacy",
    "/terms",
    "/cookie",
    "/captcha",
    "/challenge",
    "/cdn-cgi/",
    "/blocked",
    "/bot-check",
    "/security-check",
    "/access-denied",
    "/denied",
)
TRAP_QUERY_KEYS = {
    "captcha",
    "challenge",
    "cf_chl",
    "__cf_chl_tk",
    "__cf_chl_rt_tk",
    "spam",
}
BYPASS_WALL_COOLDOWN_SECONDS = 30

CHALLENGE_MARKERS = (
    "press & hold to confirm you are",
    "access to this page has been denied",
    "verify you are human",
    "verify you are a human",
    "are you a robot",
    "unusual traffic",
    "automated queries",
    "pardon our interruption",
    "checking your browser",
    "checking if the site connection is secure",
    "enable javascript and cookies to continue",
    "attention required",
    "ddos protection",
    "bot check",
    "spam detection",
    "security check to continue",
    "please complete the security check",
    "complete the captcha",
    "complete the recaptcha",
    "complete the hcaptcha",
    "why have i been blocked",
    "request unsuccessful. incapsula",
    "sucuri website firewall",
)
CHALLENGE_STATUS = {401, 403, 429, 503}
LOOP_REPEAT_LIMIT = 2
CONSECUTIVE_CHALLENGE_LIMIT = 2
CONSECUTIVE_SCRAPE_FAIL_LIMIT = 2
BLOCK_REPORT = "Report Site block to Ultra team so we can look into it."


def looks_blocked(message: str) -> bool:
    lowered = str(message or "").lower()
    if re.search(r"(?:^|[^\d/])(401|403|429|503)(?:[^\d]|$)", lowered):
        return True
    return bool(
        re.search(
            r"bot[- ]check|captcha|cf-challenge|cloudflare|access denied|\bblocked\b|\bdenied\b|"
            r"could not crawl|requires a login|login wall|"
            r"(?:bot|browser|security|cloudflare).{0,24}challenge|"
            r"challenge.{0,24}(?:page|check|wall)",
            lowered,
        )
    )


def _start_url(source: dict[str, Any]) -> str:
    return str(source.get("crawl_url") or source["url"])


def _patterns(source: dict[str, Any], defaults: dict[str, Any]) -> list[str]:
    patterns = source.get("listing_patterns") or defaults.get("listing_patterns") or []
    return [str(item) for item in patterns]


SCOPES = {"site", "products", "listings", "videos", "contact", "linkedin", "other"}
ITEM_SCOPES = {"listings", "products", "videos", "contact", "linkedin"}


def apply_scope(source: dict[str, Any], scope: str, intent: str = "") -> dict[str, Any]:
    """Adjust listing patterns for entire-site, products, listings, or a custom goal."""
    scoped = dict(source)
    text = intent.lower()
    scoped["scope"] = scope if scope in SCOPES else "site"
    scoped["intent"] = intent
    if scope == "site":
        scoped["listing_patterns"] = [r"/"]
        scoped["collect_pages"] = True
        return scoped
    if scope == "products":
        scoped["listing_patterns"] = list(PRODUCT_PATTERNS)
        return scoped
    if scope == "listings":
        patterns = [str(item) for item in (scoped.get("listing_patterns") or []) if str(item).strip()]
        if not patterns:
            patterns = list(GENERIC_LISTING_PATTERNS)
        scoped["listing_patterns"] = patterns
        scoped["collect_pages"] = False
        return scoped
    if scope in {"videos", "contact", "linkedin"}:
        scoped["listing_patterns"] = [r"/"]
        scoped["visit_pages"] = True
        return scoped
    if scope == "other":
        if any(word in text for word in ("rfp", "rfq", "bid", "tender", "solicitation", "rpf")):
            scoped["listing_patterns"] = list(RFP_PATTERNS)
        elif any(word in text for word in ("product", "shop", "sku", "catalog")):
            scoped["listing_patterns"] = list(PRODUCT_PATTERNS)
        elif not scoped.get("listing_patterns"):
            scoped["listing_patterns"] = list(GENERIC_LISTING_PATTERNS)
        return scoped
    return scoped


def is_asset_url(url: str) -> bool:
    lowered = str(url or "").lower()
    path = urlparse(url).path.lower()
    if "svg+xml" in lowered or path.endswith("/image") or "/image/" in path:
        return True
    return path.endswith(ASSET_SUFFIXES)


def _path_match(haystack: str, pattern: str) -> bool:
    pattern = str(pattern or "").strip()
    if not pattern:
        return False
    if pattern.startswith("^"):
        try:
            return re.search(pattern, haystack, re.IGNORECASE) is not None
        except re.error:
            return pattern in haystack
    return pattern.lower() in haystack.lower()


def _path_allowed(url: str, source: dict[str, Any] | None) -> bool:
    """Honor a site's include_paths / exclude_paths on same-host URLs."""
    if not source:
        return True
    parsed = urlparse(url)
    haystack = f"{parsed.path}?{parsed.query}" if parsed.query else parsed.path
    for pattern in source.get("exclude_paths") or []:
        if _path_match(haystack, str(pattern)):
            return False
    includes = [str(p) for p in (source.get("include_paths") or []) if str(p).strip()]
    if includes and not any(_path_match(haystack, item) for item in includes):
        return False
    return True


def _item_url(url: str, start: str, source: dict[str, Any], defaults: dict[str, Any]) -> bool:
    scope = str(source.get("scope") or "site")
    if not _keep_url(url, start, scope, source):
        return False
    if scope in {"listings", "products"}:
        return matches_any(url, _patterns(source, defaults))
    return True


def _crawl_url(url: str, start: str, source: dict[str, Any], defaults: dict[str, Any]) -> bool:
    scope = str(source.get("scope") or "site")
    if scope in {"listings", "products"}:
        return _item_url(url, start, source, defaults)
    return _keep_url(url, start, scope, source)


def _scrape_failed(message: str) -> bool:
    lowered = str(message or "").lower()
    return any(
        bit in lowered
        for bit in (
            "timeout",
            "timed out",
            "502",
            "receiver is gone",
            "navigation failed",
            "could not open a tab",
        )
    )


def _engine_tab_dead(message: str) -> bool:
    lowered = str(message or "").lower()
    return "could not open a tab" in lowered or "receiver is gone" in lowered


def _keep_url(
    url: str, start: str, scope: str = "site", source: dict[str, Any] | None = None
) -> bool:
    if url.startswith("mailto:") or url.startswith("tel:"):
        return scope == "contact"
    if is_asset_url(url):
        return False
    host = _host(url)
    if scope == "linkedin" and host.endswith("linkedin.com"):
        return not is_trap_url(url)
    if scope == "videos" and (
        any(bit in host for bit in ("youtube.com", "youtu.be", "vimeo.com", "dailymotion.com", "loom.com"))
        or host == _host(start)
    ):
        return not is_trap_url(url)
    if host != _host(start):
        return scope in {"listings", "products"} and not is_trap_url(url)
    if is_trap_url(url):
        return False
    return _path_allowed(url, source)


def is_trap_url(url: str) -> bool:
    parsed = urlparse(url)
    path = parsed.path.lower()
    if any(bit in path for bit in SKIP_PATH_BITS):
        return True
    query = {key.lower() for key in parse_qs(parsed.query)}
    return bool(query & TRAP_QUERY_KEYS)


NEXT_LINK_TEXT = re.compile(r"^\s*(?:next|next page|older|more results?)\b", re.IGNORECASE)
REL_NEXT = re.compile(
    r'<a\b[^>]*rel=["\'][^"\']*\bnext\b[^"\']*["\'][^>]*href=["\']([^"\']+)["\']',
    re.IGNORECASE | re.DOTALL,
)
REL_NEXT_REV = re.compile(
    r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*rel=["\'][^"\']*\bnext\b[^"\']*["\']',
    re.IGNORECASE | re.DOTALL,
)
PAGE_QUERY = re.compile(r"([?&])page=(\d+)", re.IGNORECASE)


def find_next_pages(doc: dict[str, Any], start: str, limit: int = 4) -> list[str]:
    """Pagination URLs from a search-results page, for deeper discovery.

    These are frontiers, not listing pages: crawling them surfaces more
    listing links through the normal per-page extraction.
    """
    found: list[str] = []
    seen: set[str] = set()
    base = normalize_url(start)

    def add(href: str) -> None:
        if not href or href in seen:
            return
        if href.startswith("/") and start:
            href = urljoin(start, href)
        if not href.startswith("http"):
            return
        href = normalize_url(href)
        if href == base or href in seen:
            return
        seen.add(href)
        found.append(href)

    html = str(doc.get("html") or "")
    for match in REL_NEXT.findall(html) + REL_NEXT_REV.findall(html):
        add(match)
    for text, href in MARKDOWN_LINK.findall(str(doc.get("markdown") or "")):
        if NEXT_LINK_TEXT.match(text):
            add(href)
    page_match = PAGE_QUERY.search(start)
    if page_match:
        current = int(page_match.group(2))
        for nxt in range(current + 1, current + 1 + limit):
            add(PAGE_QUERY.sub(lambda m: f"{m.group(1)}page={nxt}", start, count=1))
    # Zillow-style searches paginate inside the searchQueryState JSON blob.
    state_match = re.search(r"[?&]searchQueryState=([^&#]+)", start)
    if state_match:
        try:
            state = json.loads(unquote(state_match.group(1)))
            if isinstance(state, dict):
                for nxt in range(2, 2 + limit):
                    paged = json.loads(json.dumps(state))
                    paged["pagination"] = {"pageNumber": nxt}
                    encoded = quote(json.dumps(paged, separators=(",", ":")), safe="")
                    add(start[: state_match.start(1)] + encoded + start[state_match.end(1):])
        except (json.JSONDecodeError, ValueError):
            pass
    return found[:limit]


def challenge_reason(
    url: str,
    status: Any,
    markdown: str,
    title: str = "",
    html: str = "",
) -> str | None:
    """Return a block reason when a public page is a bot wall or login trap."""
    code = status if isinstance(status, int) else None
    text = f"{title}\n{markdown}".lower()
    html_text = html.lower()
    if any(marker in text for marker in CHALLENGE_MARKERS):
        return f"Bot check blocked {url}"
    if "cf-challenge" in html_text or "cf-browser-verification" in html_text:
        return f"Bot check blocked {url}"
    if code in CHALLENGE_STATUS:
        return f"HTTP {code} on {url}"
    if "did you forget your password" in text or str(title).endswith("Login"):
        return f"This page requires a login: {url}"
    if is_trap_url(url) and any(bit in urlparse(url).path.lower() for bit in ("/login", "/signin")):
        return f"This page requires a login: {url}"
    return None


def _bot_wall_doc(doc: dict[str, Any]) -> bool:
    """True when a scraped page is a bot wall a stealth browser might pass.

    Narrower than challenge_reason: login walls and traps do not count, since
    the stealth browser would hit the same wall."""
    meta = _metadata(doc)
    code = meta.get("status_code") or meta.get("statusCode")
    if isinstance(code, int) and code in CHALLENGE_STATUS:
        return True
    text = f"{meta.get('title') or ''}\n{doc.get('markdown') or ''}".lower()
    if any(marker in text for marker in CHALLENGE_MARKERS):
        return True
    html = str(doc.get("html") or "").lower()
    return "cf-challenge" in html or "cf-browser-verification" in html


def content_fingerprint(title: str, markdown: str) -> str:
    compact = re.sub(r"\s+", " ", f"{title}\n{markdown}").strip().lower()[:800]
    return hashlib.sha1(compact.encode("utf-8", "ignore")).hexdigest()


def _collect_from_doc(
    doc: dict[str, Any], source: dict[str, Any], defaults: dict[str, Any], start: str
) -> list[dict[str, str]]:
    scope = str(source.get("scope") or "site")
    intent = str(source.get("intent") or "")
    markdown = doc.get("markdown") or ""
    html = str(doc.get("html") or "")
    raw_html = str(doc.get("raw_html") or doc.get("rawHtml") or "")
    meta_title = ""
    metadata = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    if isinstance(metadata, dict):
        meta_title = str(metadata.get("title") or "")
    page_url = str(doc.get("url") or start)
    if scope == "contact":
        return extract_contacts(
            url=page_url,
            markdown=markdown,
            html=html,
            links=doc.get("links"),
            title=meta_title,
            intent=intent,
            native_emails=doc.get("emails"),
            native_phones=doc.get("phoneNumbers"),
        )
    if scope == "videos":
        return extract_videos(
            markdown=markdown,
            links=doc.get("links"),
            base_url=start,
            intent=intent,
        )
    if scope == "linkedin":
        return extract_linkedin(
            markdown=markdown,
            html=html,
            links=doc.get("links"),
            intent=intent,
        )
    return extract_listings(
        markdown=markdown,
        html=html,
        raw_html=raw_html,
        links=doc.get("links"),
        patterns=_patterns(source, defaults),
        base_url=page_url or start,
    )


def _merge(existing: dict[str, dict[str, str]], incoming: list[dict[str, str]]) -> None:
    for item in incoming:
        url = normalize_url(item.get("url") or "")
        if not url:
            continue
        item["url"] = url
        current = existing.get(url)
        if current is None:
            existing[url] = dict(item)
            continue
        merge_listing_fields(current, item)
        if item.get("source") and not current.get("source"):
            current["source"] = item["source"]


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def resolve_source(url: str, config: dict[str, Any]) -> dict[str, Any]:
    """Match a typed URL to a known seed, or build a generic public source."""
    host = _host(url)
    for source in config.get("sources") or []:
        if not isinstance(source, dict) or not source.get("url"):
            continue
        seed = str(source.get("crawl_url") or source["url"])
        if _host(seed) == host:
            matched = dict(source)
            typed_path = urlparse(url).path.rstrip("/") or "/"
            home_path = urlparse(str(source["url"])).path.rstrip("/") or "/"
            if typed_path in {"/", home_path} and source.get("crawl_url"):
                matched["crawl_url"] = str(source["crawl_url"])
            else:
                matched["crawl_url"] = url
            if "publicpurchase.com" in host and "/buyer/public/home" in url:
                matched["crawl_url"] = url.split("#", 1)[0].replace(
                    "/buyer/public/home", "/buyer/public/publicInfo"
                )
            matched["url"] = url
            return matched
    return {
        "id": "custom",
        "kind": fallback_kind(),
        "name": host or "custom",
        "url": url,
        "crawl_url": url,
        "listing_patterns": list(GENERIC_LISTING_PATTERNS),
    }


def sam_public_listings(limit: int = 25) -> list[dict[str, str]]:
    """SAM.gov search HTML is a SPA, but the public search API returns opportunities."""
    response = httpx.get(
        "https://sam.gov/api/prod/sgs/v1/search/",
        params={
            "index": "opp",
            "page": 0,
            "size": max(1, min(limit, 100)),
            "sort": "-modifiedDate",
            "mode": "search",
            "is_active": "true",
        },
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=20.0,
    )
    response.raise_for_status()
    payload = response.json()
    rows = ((payload.get("_embedded") or {}).get("results") or []) if isinstance(payload, dict) else []
    found: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        notice = str(row.get("_id") or "").strip()
        if not notice:
            continue
        found.append(
            {
                "url": f"https://sam.gov/opp/{notice}/view",
                "title": str(row.get("title") or notice),
                "source": "sam-api",
            }
        )
    return found


SITEMAP_PATHS = ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")
SITEMAP_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)
BYPASS_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


PLAIN_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Upgrade-Insecure-Requests": "1",
    "Sec-CH-UA": '"Chromium";v="141", "Google Chrome";v="141", "Not/A)Brand";v="24"',
    "Sec-CH-UA-Mobile": "?0",
    "Sec-CH-UA-Platform": '"macOS"',
}


def _plain_doc(url: str, timeout: float = 25.0) -> dict[str, Any] | None:
    """Bypass fast path: fetch server-rendered HTML directly, no browser.

    Many listing sites (Zillow included) ship their data in __NEXT_DATA__ /
    JSON-LD on the initial response. A plain fetch is far faster than a
    browser render and, when it returns a real page, the extraction path
    (cards, JSON-LD, embedded state) works on the raw HTML as-is. Returns
    None for walls, errors, or thin SPA shells so the caller falls back to
    the engine.
    """
    try:
        response = httpx.get(url, headers=PLAIN_HEADERS, follow_redirects=True, timeout=timeout)
    except httpx.HTTPError:
        return None
    if response.status_code in CHALLENGE_STATUS or response.status_code >= 400:
        return None
    html = response.text
    from html import unescape as _unescape

    text = _unescape(re.sub(r"<script\b[^>]*>.*?</script>", " ", html, flags=re.I | re.S))
    text = _unescape(re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.I | re.S))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    lowered = text.lower()
    if any(marker in lowered for marker in CHALLENGE_MARKERS) or len(text) < 300:
        return None
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    title = _unescape(title_match.group(1).strip()) if title_match else ""
    links = re.findall(r'href=["\']((?:https?://[^"\']+|/[^"\']*))["\']', html, re.I)
    return {
        "markdown": text[:60_000],
        "html": html,
        "raw_html": html,
        "links": links,
        "metadata": {"title": title, "url": url, "status_code": response.status_code},
    }


def _plain_get(url: str) -> str:
    response = httpx.get(
        url,
        headers={"User-Agent": BYPASS_USER_AGENT},
        follow_redirects=True,
        timeout=20.0,
    )
    response.raise_for_status()
    raw = response.content
    # Some hosts serve .xml.gz sitemaps as raw gzip bytes (no Content-Encoding
    # header), which httpx leaves compressed and the <loc> scan would miss.
    if raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except OSError:
            pass
    return raw.decode("utf-8", errors="ignore")[:2_000_000]


def _fetch_sitemap_bodies(urls: list[str]) -> list[str]:
    """Fetch sitemap files concurrently; order preserved, failures dropped."""
    if not urls:
        return []

    def fetch(url: str) -> str | None:
        try:
            return _plain_get(url)
        except httpx.HTTPError:
            return None

    if len(urls) == 1:
        body = fetch(urls[0])
        return [body] if body is not None else []
    with ThreadPoolExecutor(max_workers=6) as pool:
        return [body for body in pool.map(fetch, urls) if body is not None]


def sitemap_urls(start: str, limit: int = 200) -> list[str]:
    """Collect URLs from robots.txt sitemaps plus common sitemap paths.

    Bypass mode reads the sitemaps directly, so robots.txt Disallow rules and
    crawl delays never trim the candidate list. Sitemap indexes are expanded
    one level: their entries point at more sitemaps, not pages, so a single
    index can otherwise crowd the whole budget (Zillow's robots.txt is mostly
    gzipped indexes whose real page URLs live in the nested files).
    """
    parsed = urlparse(start)
    if not parsed.scheme or not parsed.netloc:
        return []
    base = f"{parsed.scheme}://{parsed.netloc}"
    candidates: list[str] = []
    try:
        robots_text = _plain_get(f"{base}/robots.txt")
        candidates.extend(match for match in re.findall(r"(?im)^sitemap:\s*(\S+)", robots_text))
    except httpx.HTTPError:
        pass
    candidates.extend(f"{base}{path}" for path in SITEMAP_PATHS)
    found: list[str] = []
    child_groups: list[list[str]] = []
    seen: set[str] = set()

    def harvest(body: str) -> None:
        for hit in SITEMAP_LOC.findall(body):
            url = hit.strip()
            if not url or url in seen:
                continue
            seen.add(url)
            found.append(url)

    direct: list[str] = []
    for body in _fetch_sitemap_bodies(candidates):
        if "<sitemapindex" in body.lower():
            group: list[str] = []
            for hit in SITEMAP_LOC.findall(body):
                child = hit.strip()
                if child and child not in seen:
                    seen.add(child)
                    group.append(child)
            if group:
                child_groups.append(group)
        else:
            direct.append(body)
    # Cap child fetches: a single index can list thousands of children (Zillow's
    # off-market index alone has 5000), and each child costs a network round
    # trip. "latest" children first — they carry the active listings — then
    # round-robin across index groups so no single sitemap eats the budget.
    budget = 20 + max(limit // 5, 20)
    picked = [c for group in child_groups for c in group if "latest" in c][:budget]
    picked_set = set(picked)
    queues = [[c for c in group if c not in picked_set] for group in child_groups]
    while len(picked) < budget and any(queues):
        for queue in queues:
            if queue:
                picked.append(queue.pop(0))
                if len(picked) >= budget:
                    break
    # Nested sitemaps carry the real page URLs, so they come first. Each file
    # gets a fair share of the budget so one large or irrelevant sitemap (Zillow's
    # mortgageapi) cannot crowd out the rest; a refill pass spends the remainder.
    nested = _fetch_sitemap_bodies(picked)
    share = max(limit // max(len(nested), 1), 1)
    for body in nested:
        before = len(found)
        harvest(body)
        if len(found) - before > share:
            del found[before + share :]
    for body in nested + direct:
        if len(found) >= limit:
            break
        harvest(body)
    return found[:limit]


def page_issue(url: str, status: Any, markdown: str, title: str = "", html: str = "") -> str | None:
    blocked = challenge_reason(url, status, markdown, title, html)
    if blocked:
        return blocked
    text = f"{title}\n{markdown}"
    code = status if isinstance(status, int) else None
    if code == 404:
        return f"HTTP {code} on {url}"
    if "Please" in text and "log in" in text.lower() and "open bids" in text.lower():
        return "This agency hides open bids behind a login"
    if "Start Browsing Now" in text and "bidId=" not in text:
        return "Public Purchase home has no public bid rows"
    if "0 Properties Listed" in text and "Input a location" in text:
        return "HUD search needs a location, for example ?citystate=TX"
    if "Set Your Search Criteria" in text:
        return "SAM.gov search results did not render"
    if "File Not Found - Error 404" in text:
        return f"HTTP 404 on {url}"
    if not markdown.strip():
        return f"Empty page from {url}"
    return None


def _page_record(url: str, doc: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    markdown = doc.get("markdown") or ""
    title = document_title(
        html=str(doc.get("html") or ""),
        metadata=meta,
        fallback=str(meta.get("title") or ""),
    )
    return {
        "url": url,
        "title": title,
        "status_code": meta.get("status_code") or meta.get("statusCode"),
        "markdown_chars": len(markdown),
        "link_count": len(flatten_links(doc.get("links"))),
        "preview": markdown[:1600],
        "markdown": markdown,
    }


def _listing_record(item: dict[str, str], source: dict[str, Any]) -> dict[str, str]:
    record = {
        "id": listing_id(item["url"]),
        "title": item.get("title") or "",
        "url": item["url"],
        "source": str(source.get("id") or "custom"),
        "kind": ",".join(source.get("kinds") or [source.get("kind") or fallback_kind()]),
    }
    skip = {"id", "url", "source", "kind", "title_kind"}
    for key, value in item.items():
        if key in skip:
            continue
        text = str(value or "").strip()
        if text or key in {"title", "description", "price"}:
            record[key] = text
    raw_title = normalize_title_text(record.get("title") or "")
    if item.get("title_kind") == "page" and raw_title and not is_cta_title(raw_title):
        record["title"] = raw_title
    elif useful_title(raw_title):
        record["title"] = useful_title(raw_title)
    else:
        record["title"] = humanize_slug(item.get("url") or "") or listing_id(item["url"])
    return record


def harvest_source(
    client: Any,
    source: dict[str, Any],
    defaults: dict[str, Any],
    timeout_ms: int,
    crawl_limit: int,
    map_limit: int,
    on_event: EventFn | None = None,
    should_stop: StopFn | None = None,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    opts = options or {}
    source = apply_scope(
        source,
        str(opts.get("scope") or source.get("scope") or "site"),
        str(opts.get("intent") or source.get("intent") or ""),
    )
    pause_seconds = max(0.0, float(opts.get("pause_seconds") or 0))
    skip_crawled = bool(opts.get("skip_crawled"))
    bypass = bool(opts["bypass"]) if "bypass" in opts else bool(source.get("bypass"))
    fail_limit = CONSECUTIVE_SCRAPE_FAIL_LIMIT * (3 if bypass else 1)
    # Bypass mode routes bot-walled pages through a shared stealth browser
    # (CloakBrowser + NopeCHA). It lives for the process lifetime; atexit closes it.
    stealth = shared_stealth_browser() if bypass else None
    prior_crawled = load_crawled_urls() if skip_crawled else set()
    start = _start_url(source)
    listings: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    pages: list[dict[str, Any]] = []
    page_docs: dict[str, dict[str, Any]] = {}
    seen_listings: set[str] = set()
    seen_pages: set[str] = set()
    fingerprints: list[str] = []
    found_emails: dict[str, str] = {}
    found_phones: dict[str, str] = {}
    pending_crawled: list[str] = []  # flushed in batches, not per page
    host_wall_until: dict[str, float] = {}  # bypass: per-host wall cooldown
    external_listing_keys: set[str] = set()  # cross-host card originals
    consecutive_challenges = 0
    consecutive_scrape_failures = 0
    halt_reason = ""
    run_blocked = False
    report_sent = False
    reached_site = False

    def stopped() -> bool:
        return bool(halt_reason) or bool(should_stop and should_stop())

    def mark_site_unreachable() -> None:
        nonlocal run_blocked, report_sent
        if reached_site:
            return
        run_blocked = True
        if report_sent:
            return
        report_sent = True
        emit(
            {
                "type": "log",
                "level": "warn",
                "message": BLOCK_REPORT,
                "blocked": True,
                "site_unreachable": True,
            }
        )

    def halt(reason: str, blocked: bool | None = None) -> None:
        nonlocal halt_reason
        if halt_reason:
            return
        halt_reason = reason
        errors.append(reason)
        is_blocked = looks_blocked(reason) if blocked is None else blocked
        unreachable = is_blocked and not reached_site
        emit(
            {
                "type": "error",
                "stage": "guard",
                "message": reason,
                "blocked": is_blocked,
                "site_unreachable": unreachable,
            }
        )
        if unreachable:
            mark_site_unreachable()
        emit(
            {
                "type": "status",
                "phase": "stopped",
                "message": reason,
                "blocked": is_blocked,
                "site_unreachable": unreachable,
            }
        )

    def emit(event: dict[str, Any]) -> None:
        if on_event:
            on_event(event)

    def soft_warn(message: str) -> None:
        """Record a problem without halting the crawl. Used by bypass mode."""
        if message not in errors:
            errors.append(message)
        emit({"type": "log", "level": "warn", "message": message})

    def publish_listings(incoming: list[dict[str, str]]) -> None:
        kept = []
        for item in incoming:
            if _item_url(item["url"], start, source, defaults):
                kept.append(item)
            elif (
                item.get("source") in {"html", "card", "markdown"}
                and useful_title(item.get("title") or "")
                and _host(item["url"]) != _host(start)
                and (
                    len([p for p in urlparse(item["url"]).path.split("/") if p]) >= 2
                    or any(re.search(r"\d", v) for values in parse_qs(urlparse(item["url"]).query).values() for v in values)
                )
                and _keep_url(item["url"], start, str(source.get("scope") or "site"), source)
            ):
                # External original linked from a titled card (county index
                # -> auction detail page). Phase 2 follows these.
                external_listing_keys.add(crawled_key(item["url"]))
                kept.append(item)
        align_listing_fields(kept)
        _merge(listings, kept)
        for item in kept:
            url = item["url"]
            before = dict(listings[url])
            merge_listing_fields(listings[url], item)
            record = _listing_record(listings[url], source)
            if url in seen_listings:
                if record != _listing_record(before, source):
                    emit({"type": "listing", "listing": record})
                continue
            seen_listings.add(url)
            emit({"type": "listing", "listing": record})

    def publish_contacts(title: str, markdown: str, html: str, doc: dict[str, Any] | None = None) -> None:
        found = collect_page_contacts(
            title=title,
            markdown=markdown,
            html=html,
            native_emails=(doc or {}).get("emails"),
            native_phones=(doc or {}).get("phoneNumbers"),
        )
        changed = False
        for email in found["emails"]:
            if email not in found_emails:
                found_emails[email] = email
                changed = True
        for phone in found["phones"]:
            digits = re.sub(r"\D", "", phone)
            if digits and digits not in found_phones:
                found_phones[digits] = phone
                changed = True
        if changed:
            emit(
                {
                    "type": "contacts",
                    "emails": list(found_emails.values()),
                    "phones": list(found_phones.values()),
                    "count": len(found_emails) + len(found_phones),
                }
            )

    def publish_page(url: str, doc: dict[str, Any], meta: dict[str, Any]) -> str | None:
        nonlocal consecutive_challenges, reached_site
        url = normalize_url(url)
        record = _page_record(url, doc, meta)
        stored = {key: value for key, value in record.items() if key != "markdown"}
        html = str(doc.get("html") or "")
        contacts = collect_page_contacts(
            title=str(stored.get("title") or ""),
            markdown=record.get("markdown") or "",
            html=html,
            native_emails=doc.get("emails"),
            native_phones=doc.get("phoneNumbers"),
        )
        if contacts["emails"]:
            stored["emails"] = contacts["emails"]
            record["emails"] = contacts["emails"]
        if contacts["phones"]:
            stored["phones"] = contacts["phones"]
            record["phones"] = contacts["phones"]
        page_docs[url] = record
        if url not in seen_pages:
            seen_pages.add(url)
            pages.append(stored)
        emit({"type": "page", "page": stored})
        issue = page_issue(
            url,
            stored.get("status_code"),
            record.get("markdown") or "",
            str(stored.get("title") or ""),
            html,
        )
        fingerprint = content_fingerprint(str(stored.get("title") or ""), record.get("markdown") or "")
        fingerprints.append(fingerprint)
        blocked = challenge_reason(
            url,
            stored.get("status_code"),
            record.get("markdown") or "",
            str(stored.get("title") or ""),
            html,
        )
        if issue:
            if issue == "SAM.gov search results did not render":
                emit({"type": "log", "level": "warn", "message": issue})
            else:
                errors.append(issue)
                page_blocked = bool(blocked) or looks_blocked(issue)
                emit(
                    {
                        "type": "error",
                        "stage": "page",
                        "message": issue,
                        "blocked": page_blocked,
                        "site_unreachable": page_blocked and not reached_site,
                    }
                )
                if page_blocked and not reached_site:
                    mark_site_unreachable()
        if blocked:
            host_wall_until[_host(url)] = time.time() + 60.0
            consecutive_challenges += 1
            emit(
                {
                    "type": "log",
                    "level": "warn",
                    "message": f"Skipped blocked page {url}",
                }
            )
            if fingerprints.count(fingerprint) >= LOOP_REPEAT_LIMIT:
                if bypass:
                    soft_warn(f"Bypass: repeated bot-check loop on {url}, skipping these pages")
                else:
                    halt(f"Stopped: bot-check loop on {url}", blocked=True)
            elif consecutive_challenges >= CONSECUTIVE_CHALLENGE_LIMIT:
                if bypass:
                    soft_warn("Bypass: repeated bot checks, pushing through instead of stopping")
                else:
                    halt("Stopped: repeated bot checks, skipping remaining pages", blocked=True)
            if bypass:
                consecutive_challenges = 0
            return blocked
        reached_site = True
        pending_crawled.append(url)
        if len(pending_crawled) >= 10:
            remember_crawled_urls(pending_crawled)
            pending_crawled.clear()
        prior_crawled.add(crawled_key(url))
        consecutive_challenges = 0
        consecutive_scrape_failures = 0
        publish_contacts(str(stored.get("title") or ""), record.get("markdown") or "", html, doc)
        if fingerprints.count(fingerprint) >= LOOP_REPEAT_LIMIT and len(record.get("markdown") or "") < 400:
            halt(f"Stopped: repeated page loop on {url}")
            return "loop"
        image = extract_listing_image(
            markdown=record.get("markdown") or "",
            html=html,
            metadata=meta,
            images=doc.get("images"),
            base_url=url,
        )
        match = next((item for item in listings.values() if normalize_url(item["url"]) == url), None)
        page_fields = listing_from_page(
            url=url,
            title=str(stored.get("title") or ""),
            markdown=record.get("markdown") or "",
            html=html,
            raw_html=str(doc.get("raw_html") or doc.get("rawHtml") or ""),
            metadata=meta,
        )
        if image:
            page_fields["image"] = image
        scope_name = str(source.get("scope") or "site")
        if match is not None:
            before = dict(match)
            merge_listing_fields(match, page_fields)
            if _listing_record(match, source) != _listing_record(before, source):
                emit({"type": "listing", "listing": _listing_record(match, source)})
        elif scope_name in {"site", "other"} and _keep_url(url, start, scope_name, source):
            publish_listings([page_fields])
        elif scope_name in {"listings", "products"} and _item_url(url, start, source, defaults):
            publish_listings([page_fields])
        page_doc = dict(doc)
        page_doc["url"] = url
        publish_listings(_collect_from_doc(page_doc, source, defaults, start))
        return None

    engine_recycled = False

    def recycle_engine() -> bool:
        nonlocal client, engine_recycled
        if engine_recycled or stopped():
            return False
        engine_recycled = True
        emit(
            {
                "type": "log",
                "level": "warn",
                "message": "Engine browser tab died, restarting Firecrawl Local",
            }
        )
        if not restart_local_engine():
            emit(
                {
                    "type": "log",
                    "level": "warn",
                    "message": "Could not restart Firecrawl Local",
                }
            )
            return False
        if isinstance(client, Firecrawl):
            client = make_client(timeout=max(75.0, timeout_ms / 1000 + 15))
        emit({"type": "log", "level": "ok", "message": "Firecrawl Local restarted"})
        return True

    def fetch_via_stealth(url: str) -> dict[str, Any] | None:
        """Bypass mode: retry a bot-walled page through the stealth browser."""
        if stealth is None or stealth.failed or stopped():
            return None
        try:
            doc = stealth.scrape(url, timeout_ms=min(timeout_ms, 30_000))
        except Exception as exc:  # noqa: BLE001
            soft_warn(f"Bypass: stealth browser could not read {url}: {exc}")
            return None
        if _bot_wall_doc(doc):
            soft_warn(f"Bypass: stealth browser still hit a bot wall on {url}")
            return None
        emit({"type": "log", "level": "ok", "message": f"Bypass: stealth browser read {url}"})
        return doc

    # Bypass: a small retry budget instead of a single one-shot, so a walled
    # start page cannot consume the whole cooldown before the listing pages
    # even get a turn. One retry per ~2 pages of budget, capped at 3.
    wall_retry_budget = max(1, min(3, max(0, int(crawl_limit or 0)) // 2))
    wall_retries = wall_retry_budget

    # Heavy pages (Zillow search-state URLs) can blow past the engine's
    # internal navigation timeout and come back as a 502. Each page gets a
    # small fresh-retry budget (see scrape_page), capped globally so one
    # pathological crawl cannot retry forever.
    timeout_retry_total = 0
    TIMEOUT_RETRY_CAP = 8

    def stealth_unusable() -> bool:
        return stealth is None or stealth.failed

    def wall_cooldown() -> bool:
        """Bypass mode: some sites (Zillow) rate-limit into a temporary wall
        that cools off after a pause. Wait, then return True to retry once."""
        nonlocal wall_retries
        if wall_retries <= 0:
            return False
        wall_retries -= 1
        prefix = "Bypass: " if bypass else ""
        emit(
            {
                "type": "log",
                "level": "warn",
                "message": f"{prefix}Bot check cool-down, waiting {BYPASS_WALL_COOLDOWN_SECONDS}s before one retry",
            }
        )
        deadline = time.time() + BYPASS_WALL_COOLDOWN_SECONDS
        while time.time() < deadline:
            if stopped():
                return False
            time.sleep(1.5)
        return True

    def _plain_substantive(plain: dict[str, Any], url: str, detail: bool = False) -> bool:
        # A thin JS shell (HUD's search page) is a worse doc than the
        # browser render. Only accept the plain fetch when it actually
        # carries listing links or substantial body text. Detail pages
        # legitimately have few outbound links, so accept any plain doc
        # that passed _plain_doc's wall/thin checks.
        if detail:
            return True
        if str(source.get("scope") or "site") in {"listings", "products"}:
            resolved = [
                urljoin(url, link) if link.startswith("/") else link
                for link in plain.get("links") or []
            ]
            hits = sum(1 for link in resolved if matches_any(link, _patterns(source, defaults)))
            return hits >= 3
        return len(plain.get("markdown") or "") >= 2000

    def _thin_doc(doc_dict: dict[str, Any], detail: bool = False) -> bool:
        # The engine returned a soft-wall shell (status 200, no real content).
        # A plain GET often has the server-rendered page the browser missed.
        if _bot_wall_doc(doc_dict):
            return True
        if str(source.get("scope") or "site") in {"listings", "products"}:
            links = list(flatten_links(doc_dict.get("links")))
            links += [href for _, href in MARKDOWN_LINK.findall(str(doc_dict.get("markdown") or ""))]
            hits = sum(1 for link in links if matches_any(link, _patterns(source, defaults)))
            # A search page should carry many cards; a detail page few.
            return hits < (3 if detail else 10)
        return len(str(doc_dict.get("markdown") or "")) < 300

    def scrape_page(
        url: str, fresh: bool = False, retries_left: int = 2, detail: bool = False,
        timeout_override: int | None = None,
    ) -> Any:
        # Plain HTTP first for listing/product scopes: server-rendered pages
        # (Zillow, HUD) carry the full card list in the initial response,
        # while the browser render often stops at the first viewport batch.
        # IP-level throttling is intermittent, so retry up to three times
        # before falling back to the browser engines.
        if not fresh and (bypass or str(source.get("scope") or "site") in {"listings", "products"}):
            if bypass:
                # Per-host wall cooldown: a walled host stays walled for a
                # while; waiting beats hammering it with more requests.
                until = host_wall_until.get(_host(url), 0.0)
                if until > time.time():
                    emit({"type": "log", "level": "warn",
                          "message": f"Cooling down for {_host(url)} ({until - time.time():.0f}s)"})
                    deadline = until
                    while time.time() < deadline:
                        if stopped():
                            raise CrawlStopped()
                        time.sleep(min(1.0, deadline - time.time()))
            for attempt, delay in enumerate((0.0, 2.0, 5.0)):
                if delay:
                    deadline = time.time() + delay
                    while time.time() < deadline:
                        if stopped():
                            raise CrawlStopped()
                        time.sleep(min(0.5, deadline - time.time()))
                plain = _plain_doc(url, timeout=12.0 if detail else 25.0)
                if plain is not None and _plain_substantive(plain, url, detail):
                    emit({"type": "log", "level": "ok", "message": f"Plain fetch read {url}"})
                    return plain
        if not fresh and host_wall_until.get(_host(url), 0.0) > time.time():
            # Host already walled this run: a plain GET is cheaper than
            # another browser render that is likely to wall again.
            plain = _plain_doc(url, timeout=12.0 if detail else 25.0)
            if plain is not None and _plain_substantive(plain, url, detail):
                emit({"type": "log", "level": "ok", "message": f"Host walled; plain fetch read {url}"})
                return plain
        kwargs = dict(scrape_kwargs)
        if timeout_override:
            kwargs["timeout"] = timeout_override
        if fresh:
            # Bypass: force a live render so a retry is not served the cached
            # wall document the first attempt just hit.
            kwargs["max_age"] = 0
        try:
            doc = run_interruptible(
                lambda: client.scrape(url, **kwargs),
                stopped,
                idle_note=lambda secs: emit(
                    {
                        "type": "log",
                        "level": "warn",
                        "message": f"Still reading {url} · {secs:.0f}s elapsed",
                    }
                ),
            )
        except CrawlStopped:
            raise
        except Exception as exc:
            message = str(exc)
            lowered = message.lower()
            if any(bit in lowered for bit in ("403", "429", "captcha", "challenge", "blocked")):
                if not detail:
                    fallback = fetch_via_stealth(url)
                    if fallback is not None:
                        return fallback
                    if stealth_unusable() and wall_cooldown():
                        if stopped():
                            raise CrawlStopped()
                        return scrape_page(url, fresh=True, retries_left=retries_left)
                # Detail pages skip the slow stealth/cooldown path; the
                # phase-2 wall retry handles them with a single wait.
                raise
            # Engine process gone (connection refused / max retries): restart
            # it and retry the page once with a fresh client.
            if (looks_engine_down(message) or _engine_tab_dead(message)) and recycle_engine():
                if stopped():
                    raise CrawlStopped()
                emit(
                    {
                        "type": "log",
                        "level": "warn",
                        "message": "Engine unreachable, restarting Firecrawl Local and retrying",
                    }
                )
                return run_interruptible(lambda: client.scrape(url, **scrape_kwargs), stopped)
            if not any(
                bit in lowered for bit in ("timeout", "timed out", "502", "navigation failed")
            ):
                raise
            # A timed-out or 502ed page gets fresh live retries before we give
            # up. The 30s wall cooldown only helps bot walls and Zillow-style
            # navigation 502s; a plain engine-level hang just wastes the wait,
            # so those retry after a short pause instead.
            nonlocal timeout_retry_total
            if retries_left > 0 and timeout_retry_total < TIMEOUT_RETRY_CAP:
                timeout_retry_total += 1
                retries_left -= 1
                emit(
                    {
                        "type": "log",
                        "level": "warn",
                        "message": f"Navigation timed out, retrying scrape ({retries_left} retries left for this page)",
                    }
                )
                wall_like = "502" in lowered or "navigation failed" in lowered
                if wall_like and bypass and stealth_unusable() and wall_cooldown():
                    if stopped():
                        raise CrawlStopped()
                    return scrape_page(url, fresh=True, retries_left=retries_left)
                time.sleep(1.5 if retries_left > 0 else 4.0)
                if stopped():
                    raise CrawlStopped()
                return scrape_page(url, fresh=True, retries_left=retries_left)
            raise
        doc_dict = _doc_to_dict(doc)
        if not bypass and _thin_doc(doc_dict, detail=detail):
            for attempt, delay in enumerate((0.0, 2.0)):
                if delay:
                    deadline = time.time() + delay
                    while time.time() < deadline:
                        if stopped():
                            raise CrawlStopped()
                        time.sleep(min(0.5, deadline - time.time()))
                plain = _plain_doc(url)
                if plain is not None and _plain_substantive(plain, url, detail):
                    emit({"type": "log", "level": "ok", "message": f"Engine render was thin; plain fetch read {url}"})
                    return plain
        if _bot_wall_doc(doc_dict) and not detail:
            fallback = fetch_via_stealth(url)
            if fallback is not None:
                return fallback
            if stealth_unusable() and wall_cooldown():
                if stopped():
                    raise CrawlStopped()
                return scrape_page(url, fresh=True)
        return doc

    page_budget = max(0, int(crawl_limit or 0))
    # Discovery and detail scraping are independent budgets: map should
    # surface many candidate URLs even when only a few pages get scraped.
    map_budget = max(1, int(map_limit or 1))
    if skip_crawled:
        map_budget = min(200, max(map_budget, page_budget * 4, 40))

    scrape_formats = list(defaults.get("scrape_formats") or ["markdown", "links"])
    if "html" not in scrape_formats:
        scrape_formats.append("html")
    # Firecrawl's html strips <script> tags; rawHtml keeps JSON-LD and
    # embedded state JSON, which is where price/sqft/beds live.
    if "rawHtml" not in scrape_formats and "raw_html" not in scrape_formats:
        scrape_formats.append("rawHtml")
    if "images" not in scrape_formats:
        scrape_formats.append("images")
    if str(source.get("scope") or "site") == "contact":
        for native in ("emails", "phoneNumbers"):
            if native not in scrape_formats:
                scrape_formats.append(native)
    scrape_kwargs: dict[str, Any] = {
        "formats": scrape_formats,
        "timeout": timeout_ms,
    }
    # Lazy-loaded grids (Zillow's listing cards and friends) only render their
    # photos and links once the page is scrolled. Scroll down a few viewports
    # before capture so the card blocks exist in the markdown. A site can
    # override by setting its own `actions` in its crawl config.
    actions = source.get("actions") or defaults.get("actions")
    if actions is None:
        actions = [{"type": "scroll", "direction": "down", "pause": 0.5} for _ in range(4)]
    scrape_kwargs["actions"] = actions
    wait_for = source.get("wait_for") or defaults.get("wait_for")
    if wait_for:
        scrape_kwargs["wait_for"] = wait_for

    emit(
        {
            "type": "status",
            "phase": "scrape",
            "message": f"Reading {start}",
        }
    )
    start_block = None
    next_pages: list[str] = []
    try:
        doc = _doc_to_dict(scrape_page(start))
        meta = _metadata(doc)
        start_block = publish_page(start, doc, meta)
        if start_block is None:
            next_pages = find_next_pages(doc, start)
        consecutive_scrape_failures = 0
        emit(
            {
                "type": "log",
                "level": "ok",
                "message": (
                    f"Scrape {meta.get('status_code') or meta.get('statusCode') or 'ok'}"
                    f" · {len(doc.get('markdown') or '')} chars"
                ),
            }
        )
    except CrawlStopped:
        halt_reason = halt_reason or "Stopped"
    except Exception as exc:
        message = str(exc)
        consecutive_scrape_failures += 1
        errors.append(f"scrape: {message}")
        scrape_blocked = looks_blocked(message)
        emit(
            {
                "type": "error",
                "stage": "scrape",
                "message": message,
                "blocked": scrape_blocked,
                "site_unreachable": scrape_blocked and not reached_site,
            }
        )
        if scrape_blocked:
            start_block = message
        if _engine_tab_dead(message) and not listings:
            halt(
                "Stopped: the crawl engine lost its browser tab after a restart attempt.",
                blocked=False,
            )

    if "sam.gov" in _host(start) and not listings and str(source.get("scope") or "site") in {"listings", "other"}:
        try:
            recovered = sam_public_listings(limit=max(map_limit, 10))
            if recovered:
                publish_listings(recovered)
                errors[:] = [item for item in errors if item != "SAM.gov search results did not render"]
                emit(
                    {
                        "type": "log",
                        "level": "ok",
                        "message": f"SAM.gov public search API returned {len(recovered)} opportunities",
                    }
                )
        except Exception as exc:
            errors.append(f"sam api: {exc}")
            emit({"type": "error", "stage": "sam-api", "message": str(exc)})
        if not listings:
            message = "SAM.gov search results did not render"
            if message not in errors:
                errors.append(message)
                emit({"type": "error", "stage": "page", "message": message})

    if start_block and not listings:
        if bypass:
            soft_warn(f"Bypass: start page is blocked, using sitemap discovery for {start}")
        else:
            halt(f"Stopped: start page is blocked, skipping crawl of {start}", blocked=True)

    mapped_urls: list[str] = []
    if stopped():
        emit({"type": "status", "phase": "stopped", "message": halt_reason or "Stopped after scrape"})
    elif page_budget > 0 and len(seen_pages) >= page_budget:
        emit(
            {
                "type": "log",
                "level": "ok",
                "message": f"Page limit reached · {len(seen_pages)}/{page_budget} pages",
            }
        )
    else:
        emit(
            {
                "type": "status",
                "phase": "map",
                "message": f"Mapping URLs under {start}",
            }
        )
        try:
            try:
                mapped = run_interruptible(lambda: client.map(url=start, limit=map_budget), stopped)
            except CrawlStopped:
                raise
            except Exception as exc:
                message = str(exc)
                lowered = message.lower()
                if (looks_engine_down(message) or _engine_tab_dead(message)) and recycle_engine():
                    if stopped():
                        raise CrawlStopped()
                    emit({"type": "log", "level": "warn", "message": "Engine unreachable, restarting Firecrawl Local and retrying map"})
                    mapped = run_interruptible(lambda: client.map(url=start, limit=map_budget), stopped)
                elif (
                    "502" in message
                    or "receiver is gone" in message
                    or "timeout" in lowered
                    or "timed out" in lowered
                ):
                    # Timeouts and engine hiccups both get one retry.
                    emit({"type": "log", "level": "warn", "message": "Map navigation hiccup, retrying once"})
                    time.sleep(1.5)
                    if stopped():
                        raise CrawlStopped()
                    mapped = run_interruptible(lambda: client.map(url=start, limit=map_budget), stopped)
                else:
                    raise
            mapped_links = getattr(mapped, "links", None)
            if mapped_links is None and isinstance(mapped, dict):
                mapped_links = mapped.get("links") or mapped.get("urls") or []
            urls = flatten_links(mapped_links)[:map_budget]
            scope_now = str(source.get("scope") or "site")
            if scope_now in {"listings", "products"}:
                urls = [href for href in urls if _item_url(href, start, source, defaults)]
            mapped_urls = urls
            emit(
                {
                    "type": "log",
                    "level": "ok",
                    "message": f"Map discovered {len(urls)} URLs",
                }
            )
            for href in urls:
                emit({"type": "discovered", "url": href})
            if str(source.get("scope") or "site") in {"videos", "contact", "linkedin"}:
                publish_listings(
                    _collect_from_doc(
                        {"links": mapped_links, "markdown": "", "html": "", "url": start},
                        source,
                        defaults,
                        start,
                    )
                )
            else:
                publish_listings(
                    extract_listings(
                        links=mapped_links,
                        patterns=_patterns(source, defaults),
                        base_url=start,
                    )
                )
        except CrawlStopped:
            halt_reason = halt_reason or "Stopped"
        except Exception as exc:
            errors.append(f"map: {exc}")
            emit({"type": "error", "stage": "map", "message": str(exc)})

    # Sitemap rescue: always in bypass mode, and for any run where the start
    # page itself could not be read (timeout, 502), so one slow page cannot
    # wipe the whole listing inventory. Never for a filtered search
    # (searchQueryState): the search page is the source of truth and the
    # sitemap is a global index that would flood it with unrelated listings.
    if not stopped() and (bypass or start_block is None) and "searchQueryState" not in start:
        try:
            sitemap_hits = run_interruptible(
                lambda: sitemap_urls(start, limit=max(map_budget, 100)), stopped
            )
        except CrawlStopped:
            raise
        except Exception as exc:  # noqa: BLE001
            prefix = "Bypass: " if bypass else ""
            soft_warn(f"{prefix}Sitemap lookup failed: {exc}")
            sitemap_hits = []
        if sitemap_hits:
            known = {crawled_key(item) for item in mapped_urls}
            fresh = [href for href in sitemap_hits if crawled_key(href) not in known]
            mapped_urls.extend(fresh)
            emit(
                {
                    "type": "log",
                    "level": "ok",
                    "message": f"Sitemap discovery added {len(fresh)} URLs",
                }
            )
            scope_name = str(source.get("scope") or "site")
            if scope_name in {"listings", "products"}:
                # The sitemap entries themselves are the listings (Zillow
                # homedetails and friends); publish them so a later bot wall
                # on the crawl pages cannot wipe the whole inventory. Crawled
                # pages still refine titles and fields below.
                publish_listings(
                    [
                        {"url": href, "title": "", "source": "sitemap"}
                        for href in fresh
                        if _item_url(href, start, source, defaults)
                    ]
                )

    if next_pages:
        known = {crawled_key(item) for item in mapped_urls}
        fresh_next = [href for href in next_pages if crawled_key(href) not in known]
        if fresh_next:
            mapped_urls.extend(fresh_next)
            emit(
                {
                    "type": "log",
                    "level": "ok",
                    "message": f"Pagination discovery added {len(fresh_next)} result pages",
                }
            )
    if source.get("collect_pages"):
        publish_listings(
            [
                {"url": href, "title": "", "source": "map"}
                for href in mapped_urls
                if _keep_url(href, start, str(source.get("scope") or "site"), source)
            ]
        )

    def pause_between_pages() -> None:
        if pause_seconds <= 0:
            return
        # Jitter every gap: a fixed pause looks mechanical and still trips
        # rate limits in bursts. Each page waits a random time between the
        # configured pause and 1.5x it (floor +2s for small values), so a
        # 3s setting produces 3-5s waits like a real browsing session.
        upper = max(pause_seconds + 2.0, pause_seconds * 1.5)
        delay = random.uniform(pause_seconds, upper)
        emit(
            {
                "type": "log",
                "level": "ok",
                "message": f"Pausing {delay:.1f}s between pages",
            }
        )
        deadline = time.time() + delay
        while time.time() < deadline:
            if stopped():
                return
            time.sleep(min(0.2, deadline - time.time()))

    remaining = max(0, page_budget - len(seen_pages)) if page_budget > 0 else 0
    if remaining > 0 and not stopped():
        emit(
            {
                "type": "status",
                "phase": "crawl",
                "message": f"Crawling up to {page_budget} pages · {len(seen_pages)} already read",
            }
        )
        candidates: list[str] = []
        seen_candidates: set[str] = {crawled_key(start)}
        scope_name = str(source.get("scope") or "site")
        # Phase 1 continues with pagination frontiers only (search-result
        # pages). Listing detail pages are phase 2 below, so every
        # discovered listing gets its original link followed even when
        # the discovery budget runs out.
        for href in next_pages:
            cleaned = href.split("#", 1)[0]
            key = crawled_key(cleaned)
            if key in seen_candidates:
                continue
            if not _keep_url(cleaned, start, scope_name, source):
                continue
            seen_candidates.add(key)
            candidates.append(cleaned)
        if scope_name in {"listings", "products"} and not candidates:
            emit(
                {
                    "type": "log",
                    "level": "warn",
                    "message": "No listing pages left to read within the page limit",
                }
            )
        crawled = 0
        skipped = 0
        try:
            for href in candidates:
                if stopped() or len(seen_pages) >= page_budget:
                    break
                if skip_crawled and crawled_key(href) in prior_crawled and crawled_key(href) != crawled_key(start):
                    skipped += 1
                    emit(
                        {
                            "type": "log",
                            "level": "ok",
                            "message": f"Skipped already crawled {href}",
                        }
                    )
                    continue
                pause_between_pages()
                if stopped() or len(seen_pages) >= page_budget:
                    break
                emit(
                    {
                        "type": "status",
                        "phase": "crawl",
                        "message": f"Reading {href} · {len(seen_pages) + 1}/{page_budget}",
                    }
                )
                try:
                    doc = _doc_to_dict(scrape_page(href))
                except CrawlStopped:
                    raise
                except Exception as exc:
                    message = str(exc)
                    consecutive_scrape_failures += 1
                    errors.append(f"crawl: {message}")
                    emit({"type": "error", "stage": "crawl", "message": message})
                    if consecutive_scrape_failures >= fail_limit:
                        halt(
                            f"Stopped: repeated scrape failures after {len(seen_pages)}/{page_budget} pages"
                        )
                    if halt_reason:
                        break
                    continue
                meta = _metadata(doc)
                publish_page(href, doc, meta)
                crawled += 1
                consecutive_scrape_failures = 0
                # Listings found on this frontier page join the listings
                # dict; phase 2 follows each of their original links.
                if halt_reason:
                    emit(
                        {
                            "type": "log",
                            "level": "warn",
                            "message": halt_reason,
                        }
                    )
                    break
            level = "ok" if crawled or seen_pages or skipped else "warn"
            emit(
                {
                    "type": "log",
                    "level": level,
                    "message": (
                        f"Crawl completed · {len(seen_pages)}/{page_budget} pages"
                        + (f" · skipped {skipped} already crawled" if skipped else "")
                    ),
                }
            )
            if crawled == 0 and not listings and not halt_reason and not seen_pages and not skipped:
                errors.append("Crawl returned 0 pages")
                emit({"type": "error", "stage": "crawl", "message": "Crawl returned 0 pages"})
        except CrawlStopped:
            halt_reason = halt_reason or "Stopped"
        except Exception as exc:
            message = str(exc)
            crawl_blocked = looks_blocked(message)
            errors.append(f"crawl: {message}")
            emit(
                {
                    "type": "error",
                    "stage": "crawl",
                    "message": message,
                    "blocked": crawl_blocked,
                    "site_unreachable": crawl_blocked and not reached_site,
                }
            )
            if crawl_blocked:
                mark_site_unreachable()

    # Phase 2: detail enrichment. Follow each discovered listing's original
    # link (often external, e.g. a county auction page) and pull its photo
    # and details, even when the link does not match the listing patterns.
    # Listings missing a photo go first, then ones missing key fields;
    # complete listings are not re-scraped.
    _detail_limit_opt = opts.get("detail_limit")
    detail_limit = (
        int(_detail_limit_opt)
        if _detail_limit_opt is not None
        else (page_budget if page_budget > 0 else 0)
    )
    detail_scraped = 0
    detail_skipped = 0
    if detail_limit > 0 and not stopped() and listings:

        def _needs_detail(item: dict[str, Any]) -> int:
            if not item.get("image"):
                return 0
            if not (item.get("price") or item.get("location") or item.get("beds") or item.get("baths") or item.get("sqft")):
                return 1
            return 2

        def enrich_listing(url: str, doc: dict[str, Any], meta: dict[str, Any]) -> None:
            nonlocal reached_site
            url = normalize_url(url)
            if _bot_wall_doc(doc):
                return
            html = str(doc.get("html") or "")
            record = _page_record(url, doc, meta)
            if url not in seen_pages:
                seen_pages.add(url)
                pages.append({k: v for k, v in record.items() if k != "markdown"})
            pending_crawled.append(url)
            if len(pending_crawled) >= 10:
                remember_crawled_urls(pending_crawled)
                pending_crawled.clear()
            prior_crawled.add(crawled_key(url))
            image = extract_listing_image(
                markdown=record.get("markdown") or "",
                html=html,
                metadata=meta,
                images=doc.get("images"),
                base_url=url,
            )
            page_fields = listing_from_page(
                url=url,
                title=str(record.get("title") or ""),
                markdown=record.get("markdown") or "",
                html=html,
                raw_html=str(doc.get("raw_html") or doc.get("rawHtml") or ""),
                metadata=meta,
            )
            if image:
                page_fields["image"] = image
            target = listings.get(url)
            if target is None:
                publish_listings([page_fields])
                return
            before = dict(target)
            merge_listing_fields(target, page_fields)
            if _listing_record(target, source) != _listing_record(before, source):
                emit({"type": "listing", "listing": _listing_record(target, source)})
            reached_site = True

        queue = [item for item in listings.values() if _needs_detail(item) < 2]
        queue.sort(key=_needs_detail)  # stable: discovery order within a tier
        emit(
            {
                "type": "status",
                "phase": "detail",
                "message": f"Fetching details for {len(queue)} listings · photo and data",
            }
        )
        detail_failures = 0
        detail_wall_retries = 0
        try:
            for item in queue:
                if stopped() or detail_scraped >= detail_limit:
                    break
                url = str(item.get("url") or "")
                if not url:
                    continue
                if skip_crawled and crawled_key(url) in prior_crawled and item.get("image"):
                    detail_skipped += 1
                    continue
                pause_between_pages()
                if stopped() or detail_scraped >= detail_limit:
                    break
                emit(
                    {
                        "type": "status",
                        "phase": "detail",
                        "message": f"Fetching details {url} · {detail_scraped + 1}/{detail_limit}",
                    }
                )
                try:
                    doc = _doc_to_dict(scrape_page(url, detail=True, timeout_override=30_000))
                except CrawlStopped:
                    raise
                except Exception as exc:
                    detail_failures += 1
                    errors.append(f"detail: {exc}")
                    emit({"type": "error", "stage": "detail", "message": str(exc)})
                    if detail_failures >= min(fail_limit, 3):
                        emit(
                            {"type": "log", "level": "warn",
                             "message": "Detail enrichment stopped after repeated failures"}
                        )
                        break
                    continue
                if _bot_wall_doc(doc):
                    host_wall_until[_host(url)] = time.time() + 60.0
                    # IP-level flags decay in under a minute. Wait once and
                    # re-fetch instead of dropping the listing's photo, but
                    # only while the host has not walled repeatedly.
                    if detail_wall_retries >= 2:
                        detail_failures += 1
                        errors.append(f"detail: bot wall on {url}")
                        emit({"type": "error", "stage": "detail", "message": f"Bot wall on {url}, photo not fetched"})
                        continue
                    detail_wall_retries += 1
                    emit({"type": "log", "level": "warn",
                          "message": f"Detail page walled, cooling down 20s then retrying {url}"})
                    deadline = time.time() + 20.0
                    while time.time() < deadline:
                        if stopped():
                            raise CrawlStopped()
                        time.sleep(min(1.0, deadline - time.time()))
                    try:
                        doc = _doc_to_dict(scrape_page(url, detail=True, timeout_override=30_000))
                    except CrawlStopped:
                        raise
                    except Exception as exc:
                        detail_failures += 1
                        errors.append(f"detail: {exc}")
                        emit({"type": "error", "stage": "detail", "message": str(exc)})
                        continue
                    if _bot_wall_doc(doc):
                        detail_failures += 1
                        errors.append(f"detail: bot wall on {url}")
                        emit({"type": "error", "stage": "detail", "message": f"Bot wall on {url}, photo not fetched"})
                        continue
                enrich_listing(url, doc, _metadata(doc))
                detail_scraped += 1
                detail_failures = 0
            emit(
                {
                    "type": "log",
                    "level": "ok",
                    "message": (
                        f"Detail enrichment complete · {detail_scraped} listings enriched"
                        + (f" · skipped {detail_skipped} already crawled" if detail_skipped else "")
                    ),
                }
            )
        except CrawlStopped:
            halt_reason = halt_reason or "Stopped"
        except Exception as exc:  # noqa: BLE001
            errors.append(f"detail: {exc}")
            emit({"type": "error", "stage": "detail", "message": str(exc)})

    if pending_crawled:
        remember_crawled_urls(pending_crawled)
        pending_crawled.clear()
    align_listing_fields(list(listings.values()))
    records = [_listing_record(item, source) for item in listings.values()]
    scope_name = str(source.get("scope") or "site")
    if scope_name in {"listings", "products"}:
        records = [
            row for row in records
            if _item_url(str(row.get("url") or ""), start, source, defaults)
            or crawled_key(str(row.get("url") or "")) in external_listing_keys
        ]
    align_listing_fields(records)
    records.sort(key=lambda row: row["url"])
    if not records and not halt_reason and not stopped():
        scope = str(source.get("scope") or "site")
        labels = {
            "products": "No product URLs found on the crawled pages",
            "videos": "No video links found on the crawled pages",
            "contact": "No public contact info found on the crawled pages",
            "linkedin": "No public LinkedIn links found on the crawled pages",
            "site": "No pages found on the crawled site",
        }
        message = labels.get(scope, "No listing URLs found on the crawled pages")
        if message not in errors:
            errors.append(message)
            emit({"type": "error", "stage": "listings", "message": message})
    slim_pages = [{k: v for k, v in page.items() if k != "markdown"} for page in pages]
    result = {
        "id": source["id"],
        "kind": source.get("kind"),
        "name": source.get("name"),
        "start_url": start,
        "scope": scope_name,
        "ok": bool(records),
        "listing_count": len(records),
        "page_count": len(slim_pages),
        "detail_count": detail_scraped,
        "contact_count": len(found_emails) + len(found_phones),
        "emails": list(found_emails.values()),
        "phones": list(found_phones.values()),
        "errors": errors,
        "pages": slim_pages,
        "listings": records,
    }
    emit(
        {
            "type": "done",
            "ok": result["ok"],
            "listing_count": result["listing_count"],
            "page_count": result["page_count"],
            "detail_count": result["detail_count"],
            "contact_count": result["contact_count"],
            "error_count": len(errors),
            "stopped": stopped(),
            "blocked": run_blocked,
            "site_unreachable": run_blocked,
            "message": halt_reason or ("Stopped" if stopped() else "done"),
        }
    )
    result["_page_docs"] = page_docs
    return result


def _print_event(event: dict[str, Any]) -> None:
    """CLI visibility for crawl-time logs (bypass warnings, cooldowns, etc.)."""
    if event.get("type") != "log":
        return
    message = str(event.get("message") or "")
    if not message:
        return
    level = str(event.get("level") or "log")
    marker = "!" if level == "warn" else "\u00b7"
    print(f"  {marker} {message}", flush=True)


def cmd_listings(args: argparse.Namespace) -> int:
    health = cmd_health(args)
    if health != 0:
        return health

    config = _load_sources(Path(args.config))
    defaults = config.get("defaults") or {}
    timeout_ms = int(defaults.get("timeout_ms", 60000))
    map_limit = int(args.map_limit or defaults.get("listings_map_limit") or 80)
    crawl_limit = int(args.crawl_limit or defaults.get("listings_crawl_limit") or 15)
    client = make_client(timeout=max(75.0, timeout_ms / 1000 + 15))
    run_dir = new_run_dir()
    summaries: list[dict[str, Any]] = []

    for source in config.get("sources") or []:
        if not isinstance(source, dict) or not source.get("id") or not source.get("url"):
            continue
        source_id = str(source["id"])
        if not SAFE_ID.match(source_id):
            continue
        if source.get("kind") == "smoke":
            continue
        if args.source and source_id not in args.source:
            continue
        print(f"\n[{source_id}] {_start_url(source)}")
        result = harvest_source(
            client,
            source,
            defaults,
            timeout_ms,
            crawl_limit,
            map_limit,
            on_event=_print_event,
            options={
                "scope": str(source.get("scope") or "listings"),
                "bypass": bool(getattr(args, "bypass", False)),
                "detail_limit": args.detail_limit,
            },
        )
        stored = {key: value for key, value in result.items() if not key.startswith("_")}
        write_json(run_dir / f"{source_id}.listings.json", stored)
        summaries.append(
            {
                "id": source_id,
                "ok": result["ok"],
                "listing_count": result["listing_count"],
                "page_count": result["page_count"],
                "errors": result["errors"],
            }
        )
        print(
            f"  listings={result['listing_count']} pages={result['page_count']}"
        )
        for listing in result["listings"][:8]:
            title = listing["title"] or listing["id"]
            print(f"  - {title[:80]}  {listing['url']}")
        if result["errors"]:
            for error in result["errors"]:
                print(f"  error: {error}")

    write_json(run_dir / "listings-summary.json", summaries)
    total = sum(item["listing_count"] for item in summaries)
    print(f"\nlistings complete: {total} items from {len(summaries)} sources")
    print(f"wrote: {run_dir}")
    return 0 if summaries and any(item["listing_count"] for item in summaries) else 1


def add_listings_parser(sub: argparse._SubParsersAction) -> None:
    parser = sub.add_parser(
        "listings",
        help="Crawl listing/search pages and extract item URLs",
    )
    parser.add_argument("--config", default=str(DEFAULT_SOURCES))
    parser.add_argument(
        "--source",
        action="append",
        help="Limit to a source id (repeatable)",
    )
    parser.add_argument("--crawl-limit", type=int, default=None)
    parser.add_argument("--detail-limit", type=int, default=None)
    parser.add_argument("--map-limit", type=int, default=None)
    parser.add_argument(
        "--bypass",
        action="store_true",
        help="Bypass mode: ignore robots.txt, bot checks, and warnings",
    )
    parser.set_defaults(func=cmd_listings)
