"""Crawl public listing/search pages and collect item URLs."""

from __future__ import annotations

import argparse
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from crawler.cli import (
    DEFAULT_SOURCES,
    SAFE_ID,
    _doc_to_dict,
    _load_sources,
    _metadata,
    cmd_health,
)
from crawler.client import make_client
from crawler.extract import extract_listings, flatten_links, listing_id
from crawler.store import new_run_dir, write_json

EventFn = Callable[[dict[str, Any]], None]
StopFn = Callable[[], bool]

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
)


def _start_url(source: dict[str, Any]) -> str:
    return str(source.get("crawl_url") or source["url"])


def _patterns(source: dict[str, Any], defaults: dict[str, Any]) -> list[str]:
    patterns = source.get("listing_patterns") or defaults.get("listing_patterns") or []
    return [str(item) for item in patterns]


def apply_scope(source: dict[str, Any], scope: str, intent: str = "") -> dict[str, Any]:
    """Adjust listing patterns for entire-site, products, listings, or a custom goal."""
    scoped = dict(source)
    text = intent.lower()
    if scope == "site":
        scoped["listing_patterns"] = [r"/"]
        scoped["include_paths"] = None
        scoped["collect_pages"] = True
        return scoped
    if scope == "products":
        scoped["listing_patterns"] = list(PRODUCT_PATTERNS)
        scoped["include_paths"] = None
        return scoped
    if scope == "other":
        if any(word in text for word in ("rfp", "rfq", "bid", "tender", "solicitation", "rpf")):
            scoped["listing_patterns"] = list(RFP_PATTERNS)
        elif any(word in text for word in ("product", "shop", "sku", "catalog")):
            scoped["listing_patterns"] = list(PRODUCT_PATTERNS)
        elif not scoped.get("listing_patterns"):
            scoped["listing_patterns"] = list(GENERIC_LISTING_PATTERNS)
        scoped["intent"] = intent
        return scoped
    return scoped


def _keep_url(url: str, start: str) -> bool:
    if _host(url) != _host(start):
        return False
    path = urlparse(url).path.lower()
    return not any(bit in path for bit in SKIP_PATH_BITS)


def _collect_from_doc(
    doc: dict[str, Any], source: dict[str, Any], defaults: dict[str, Any], start: str
) -> list[dict[str, str]]:
    return extract_listings(
        markdown=doc.get("markdown") or "",
        links=doc.get("links"),
        patterns=_patterns(source, defaults),
        base_url=start,
    )


def _merge(existing: dict[str, dict[str, str]], incoming: list[dict[str, str]]) -> None:
    for item in incoming:
        current = existing.get(item["url"])
        if current is None:
            existing[item["url"]] = item
            continue
        if item.get("title") and not current.get("title"):
            current["title"] = item["title"]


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
        "kind": "custom",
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


def page_issue(url: str, status: Any, markdown: str, title: str = "") -> str | None:
    text = f"{title}\n{markdown}"
    code = status if isinstance(status, int) else None
    if code in {401, 403, 404}:
        return f"HTTP {code} on {url}"
    if "Press & Hold to confirm you are" in text or "Access to this page has been denied" in text:
        return "Bot check blocked this page"
    if "Did you forget your password" in text or str(title).endswith("Login"):
        return "This page requires a login"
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
    title = meta.get("title") or ""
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
    return {
        "id": listing_id(item["url"]),
        "title": item.get("title") or "",
        "url": item["url"],
        "source": str(source.get("id") or "custom"),
        "kind": str(source.get("kind") or "custom"),
    }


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
    source = apply_scope(source, str(opts.get("scope") or "listings"), str(opts.get("intent") or ""))
    pause_seconds = max(0.0, float(opts.get("pause_seconds") or 0))
    start = _start_url(source)
    listings: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    pages: list[dict[str, Any]] = []
    page_docs: dict[str, dict[str, Any]] = {}
    seen_listings: set[str] = set()
    seen_pages: set[str] = set()

    def stopped() -> bool:
        return bool(should_stop and should_stop())

    def emit(event: dict[str, Any]) -> None:
        if on_event:
            on_event(event)

    def publish_listings(incoming: list[dict[str, str]]) -> None:
        kept = [item for item in incoming if _keep_url(item["url"], start)]
        _merge(listings, kept)
        for item in kept:
            url = item["url"]
            if url in seen_listings:
                if item.get("title") and not listings[url].get("title"):
                    listings[url]["title"] = item["title"]
                continue
            seen_listings.add(url)
            record = _listing_record(listings[url], source)
            emit({"type": "listing", "listing": record})

    def publish_page(url: str, doc: dict[str, Any], meta: dict[str, Any]) -> None:
        record = _page_record(url, doc, meta)
        stored = {key: value for key, value in record.items() if key != "markdown"}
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
        )
        if issue:
            if issue == "SAM.gov search results did not render":
                emit({"type": "log", "level": "warn", "message": issue})
            else:
                errors.append(issue)
                emit({"type": "error", "stage": "page", "message": issue})
        publish_listings(_collect_from_doc(doc, source, defaults, start))

    def scrape_page(url: str) -> Any:
        try:
            return client.scrape(url, **scrape_kwargs)
        except Exception as exc:
            message = str(exc)
            if "502" not in message and "receiver is gone" not in message:
                raise
            emit({"type": "log", "level": "warn", "message": "Engine tab died, retrying scrape"})
            time.sleep(1.5)
            return client.scrape(url, **scrape_kwargs)

    scrape_kwargs: dict[str, Any] = {
        "formats": defaults.get("scrape_formats") or ["markdown", "links"],
        "timeout": timeout_ms,
    }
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
    try:
        doc = _doc_to_dict(scrape_page(start))
        meta = _metadata(doc)
        publish_page(start, doc, meta)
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
    except Exception as exc:
        errors.append(f"scrape: {exc}")
        emit({"type": "error", "stage": "scrape", "message": str(exc)})

    if "sam.gov" in _host(start) and not listings:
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

    mapped_urls: list[str] = []
    if stopped():
        emit({"type": "status", "phase": "stopped", "message": "Stopped after scrape"})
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
                mapped = client.map(url=start, limit=map_limit)
            except Exception as exc:
                message = str(exc)
                if "502" not in message and "receiver is gone" not in message:
                    raise
                emit({"type": "log", "level": "warn", "message": "Engine tab died, retrying map"})
                time.sleep(1.5)
                mapped = client.map(url=start, limit=map_limit)
            mapped_links = getattr(mapped, "links", None)
            if mapped_links is None and isinstance(mapped, dict):
                mapped_links = mapped.get("links") or mapped.get("urls") or []
            urls = flatten_links(mapped_links)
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
            publish_listings(
                extract_listings(
                    links=mapped_links,
                    patterns=_patterns(source, defaults),
                    base_url=start,
                )
            )
        except Exception as exc:
            errors.append(f"map: {exc}")
            emit({"type": "error", "stage": "map", "message": str(exc)})

    if source.get("collect_pages"):
        publish_listings(
            [
                {"url": href, "title": href, "source": "map"}
                for href in mapped_urls
                if _keep_url(href, start)
            ]
        )

    def pause_between_pages() -> None:
        if pause_seconds <= 0:
            return
        emit(
            {
                "type": "log",
                "level": "ok",
                "message": f"Pausing {pause_seconds:g}s between pages",
            }
        )
        deadline = time.time() + pause_seconds
        while time.time() < deadline:
            if stopped():
                return
            time.sleep(min(0.2, deadline - time.time()))

    if crawl_limit > 0 and not stopped():
        emit(
            {
                "type": "status",
                "phase": "crawl",
                "message": f"Crawling up to {crawl_limit} pages",
            }
        )
        candidates: list[str] = []
        seen_candidates: set[str] = {start.rstrip("/")}
        for href in list(listings) + mapped_urls:
            cleaned = href.split("#", 1)[0]
            key = cleaned.rstrip("/")
            if key in seen_candidates or not _keep_url(cleaned, start):
                continue
            seen_candidates.add(key)
            candidates.append(cleaned)
        crawled = 0
        try:
            for href in candidates[:crawl_limit]:
                if stopped():
                    break
                pause_between_pages()
                if stopped():
                    break
                emit({"type": "status", "phase": "crawl", "message": f"Reading {href}"})
                doc = _doc_to_dict(scrape_page(href))
                meta = _metadata(doc)
                publish_page(href, doc, meta)
                crawled += 1
            level = "ok" if crawled else "warn"
            emit(
                {
                    "type": "log",
                    "level": level,
                    "message": f"Crawl completed · {crawled} pages",
                }
            )
            if crawled == 0 and not listings:
                errors.append("Crawl returned 0 pages")
                emit({"type": "error", "stage": "crawl", "message": "Crawl returned 0 pages"})
        except Exception as exc:
            errors.append(f"crawl: {exc}")
            emit({"type": "error", "stage": "crawl", "message": str(exc)})

    records = [_listing_record(item, source) for item in listings.values()]
    records.sort(key=lambda row: row["url"])
    if not records:
        message = "No listing URLs found on the crawled pages"
        if message not in errors:
            errors.append(message)
            emit({"type": "error", "stage": "listings", "message": message})
    slim_pages = [{k: v for k, v in page.items() if k != "markdown"} for page in pages]
    result = {
        "id": source["id"],
        "kind": source.get("kind"),
        "name": source.get("name"),
        "start_url": start,
        "ok": bool(records),
        "listing_count": len(records),
        "page_count": len(slim_pages),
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
            "error_count": len(errors),
            "stopped": stopped(),
        }
    )
    result["_page_docs"] = page_docs
    return result


def cmd_listings(args: argparse.Namespace) -> int:
    health = cmd_health(args)
    if health != 0:
        return health

    config = _load_sources(Path(args.config))
    defaults = config.get("defaults") or {}
    timeout_ms = int(defaults.get("timeout_ms", 60000))
    map_limit = int(args.map_limit or defaults.get("listings_map_limit") or 80)
    crawl_limit = int(args.crawl_limit or defaults.get("listings_crawl_limit") or 15)
    client = make_client(timeout=max(120.0, timeout_ms / 1000 + 30))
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
            client, source, defaults, timeout_ms, crawl_limit, map_limit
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
    parser.add_argument("--map-limit", type=int, default=None)
    parser.set_defaults(func=cmd_listings)
