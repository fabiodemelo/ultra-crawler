"""Turn crawled markdown and links into listing records."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urldefrag, urljoin, urlparse

MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
CASE_NUMBER = re.compile(r"Case #:\s*(\d{3}-\d{6})")
SKIP_TITLES = {"here", "click here", "read more", "learn more", "more", "view", "link"}


def flatten_links(raw: Any) -> list[str]:
    urls: list[str] = []
    if not raw:
        return urls
    if isinstance(raw, dict):
        for bucket in raw.values():
            urls.extend(flatten_links(bucket))
        return urls
    if not isinstance(raw, list):
        return urls
    for item in raw:
        if isinstance(item, str):
            urls.append(item)
        elif isinstance(item, dict):
            urls.append(item.get("url") or item.get("href") or "")
        else:
            urls.append(getattr(item, "url", "") or "")
    return [u for u in urls if u]


def normalize_url(url: str) -> str:
    cleaned, _frag = urldefrag(url.strip())
    return cleaned.rstrip("/")


def matches_any(url: str, patterns: list[str]) -> bool:
    return any(re.search(pattern, url, re.IGNORECASE) for pattern in patterns)


def extract_listings(
    *,
    markdown: str = "",
    links: Any = None,
    patterns: list[str] | None = None,
    base_url: str = "",
) -> list[dict[str, str]]:
    """Collect listing-like URLs from markdown anchors and raw link lists."""
    found: dict[str, dict[str, str]] = {}
    rules = patterns or [r"/"]

    def add(url: str, title: str = "", source: str = "") -> None:
        if not url:
            return
        if url.startswith("/") and base_url:
            url = urljoin(base_url, url)
        if not url.startswith("http"):
            return
        url = normalize_url(url)
        if not matches_any(url, rules):
            return
        current = found.get(url)
        clean_title = re.sub(r"\s+", " ", title).strip()
        if clean_title.lower() in SKIP_TITLES or clean_title.lower() in {"log in", "login"}:
            clean_title = ""
        if current is None:
            found[url] = {"url": url, "title": clean_title, "source": source}
            return
        if clean_title and (
            not current["title"] or current["title"].lower() in SKIP_TITLES
        ):
            current["title"] = clean_title

    for title, href in MARKDOWN_LINK.findall(markdown or ""):
        add(href, title, "markdown")
    for href in flatten_links(links):
        add(href, "", "links")
    for item in extract_case_listings(markdown or "", base_url):
        add(item["url"], item.get("title") or "", "case")
    return list(found.values())


def extract_case_listings(markdown: str, base_url: str = "") -> list[dict[str, str]]:
    """HUD cards share one search URL, so build detail pages from case numbers."""
    host = urlparse(base_url).netloc.lower()
    if "hudhomestore.gov" not in host and "case #:" not in markdown.lower():
        return []
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    lines = markdown.splitlines()
    for index, line in enumerate(lines):
        match = CASE_NUMBER.search(line)
        if not match:
            continue
        case = match.group(1)
        if case in seen:
            continue
        seen.add(case)
        title = case
        for prev in reversed(lines[max(0, index - 8) : index]):
            clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", prev).strip()
            if clean and not clean.lower().startswith("case #") and "beds" not in clean.lower():
                if re.search(r"\d", clean) and "," not in clean:
                    title = clean
                    break
        found.append(
            {
                "url": f"https://www.hudhomestore.gov/propertydetails?caseNumber={case}",
                "title": title,
                "source": "case",
            }
        )
    return found


def listing_id(url: str) -> str:
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    if query.get("caseNumber"):
        return query["caseNumber"][0]
    path = parsed.path.rstrip("/")
    return path.rsplit("/", 1)[-1] if path else url
