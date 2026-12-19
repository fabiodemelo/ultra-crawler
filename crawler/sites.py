"""Desktop site catalog: seed from sources.yaml, then persist CRUD edits."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from crawler.cli import DEFAULT_SOURCES, _load_sources
from crawler.store import project_root, write_json

KINDS = {"rfp", "real-estate", "auction", "custom"}
SCOPES = {"site", "products", "listings", "other"}
FREQUENCIES = {"once", "hourly", "6h", "daily"}
SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")


def sites_path() -> Path:
    return project_root() / "data" / "sites.json"


def public_url(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        raise ValueError("Enter a site URL")
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL must be http(s)")
    host = parsed.hostname or ""
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise ValueError("Local URLs are not crawled")
    if " " in raw or "." not in host:
        raise ValueError("Enter a real site URL, for example https://gsaauctions.gov")
    return raw


def _lines(value: Any) -> list[str]:
    if isinstance(value, str):
        items = value.replace(",", "\n").splitlines()
    elif isinstance(value, list):
        items = [str(item) for item in value]
    else:
        items = []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = item.strip()
        if not text or text in seen:
            continue
        seen.add(text)
        cleaned.append(text)
    return cleaned


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:48] or "site"


def _unique_id(name: str, existing: set[str], preferred: str = "") -> str:
    base = preferred.strip().lower() if preferred and SAFE_ID.match(preferred.strip().lower()) else _slug(name)
    candidate = base
    index = 2
    while candidate in existing:
        candidate = f"{base}-{index}"
        index += 1
    return candidate


def normalize_site(payload: dict[str, Any], *, existing_ids: set[str], site_id: str = "") -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Enter a site name")
    kind = str(payload.get("kind") or "custom").strip().lower()
    if kind not in KINDS:
        raise ValueError("Kind must be rfp, real-estate, auction, or custom")
    url = public_url(str(payload.get("url") or ""))
    crawl_raw = str(payload.get("crawl_url") or "").strip()
    crawl_url = public_url(crawl_raw) if crawl_raw else url
    scope = str(payload.get("scope") or "listings").strip().lower()
    if scope not in SCOPES:
        raise ValueError("Scope must be site, products, listings, or other")
    frequency = str(payload.get("frequency") or "once").strip().lower()
    if frequency not in FREQUENCIES:
        raise ValueError("Frequency must be once, hourly, 6h, or daily")
    try:
        pause_seconds = float(payload.get("pause_seconds", 1))
        crawl_limit = int(payload.get("crawl_limit", 8))
    except (TypeError, ValueError) as exc:
        raise ValueError("Pause and page limit must be numbers") from exc
    if pause_seconds < 0 or pause_seconds > 30:
        raise ValueError("Pause must be between 0 and 30 seconds")
    if crawl_limit < 1 or crawl_limit > 40:
        raise ValueError("Pages per crawl must be between 1 and 40")
    chosen_id = site_id or _unique_id(name, existing_ids, str(payload.get("id") or ""))
    return {
        "id": chosen_id,
        "name": name,
        "kind": kind,
        "url": url,
        "crawl_url": crawl_url,
        "listing_patterns": _lines(payload.get("listing_patterns")),
        "include_paths": _lines(payload.get("include_paths")),
        "exclude_paths": _lines(payload.get("exclude_paths")),
        "scope": scope,
        "intent": str(payload.get("intent") or "").strip()[:200],
        "pause_seconds": pause_seconds,
        "frequency": frequency,
        "crawl_limit": crawl_limit,
    }


def _seed_sites() -> list[dict[str, Any]]:
    config = _load_sources(DEFAULT_SOURCES)
    items: list[dict[str, Any]] = []
    for source in config.get("sources") or []:
        if not isinstance(source, dict) or source.get("kind") == "smoke":
            continue
        items.append(
            normalize_site(
                {
                    **source,
                    "scope": "listings",
                    "pause_seconds": 1,
                    "frequency": "once",
                    "crawl_limit": 8,
                },
                existing_ids={item["id"] for item in items},
                site_id=str(source.get("id") or ""),
            )
        )
    return items


def load_sites() -> list[dict[str, Any]]:
    path = sites_path()
    if not path.exists():
        items = _seed_sites()
        save_sites(items)
        return items
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        items = _seed_sites()
        save_sites(items)
        return items
    raw_items = payload.get("sites") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        items = _seed_sites()
        save_sites(items)
        return items
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        try:
            site = normalize_site(raw, existing_ids=seen, site_id=str(raw.get("id") or ""))
        except ValueError:
            continue
        if site["id"] in seen:
            continue
        seen.add(site["id"])
        items.append(site)
    return items


def save_sites(items: list[dict[str, Any]]) -> None:
    write_json(sites_path(), {"sites": items})


def list_sites() -> list[dict[str, Any]]:
    return load_sites()


def get_site(site_id: str) -> dict[str, Any] | None:
    return next((item for item in load_sites() if item["id"] == site_id), None)


def create_site(payload: dict[str, Any]) -> dict[str, Any]:
    items = load_sites()
    site = normalize_site(payload, existing_ids={item["id"] for item in items})
    items.append(site)
    save_sites(items)
    return site


def update_site(site_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    items = load_sites()
    index = next((i for i, item in enumerate(items) if item["id"] == site_id), None)
    if index is None:
        raise KeyError(site_id)
    others = {item["id"] for item in items if item["id"] != site_id}
    site = normalize_site(payload, existing_ids=others, site_id=site_id)
    items[index] = site
    save_sites(items)
    return site


def delete_site(site_id: str) -> None:
    items = load_sites()
    kept = [item for item in items if item["id"] != site_id]
    if len(kept) == len(items):
        raise KeyError(site_id)
    save_sites(kept)


def catalog_config() -> dict[str, Any]:
    config = _load_sources(DEFAULT_SOURCES)
    config["sources"] = load_sites()
    return config
