"""Desktop site catalog: seed from sources.yaml, then persist CRUD edits."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from crawler.cli import DEFAULT_SOURCES, _load_sources
from crawler.store import project_root, write_json
from crawler.types import fallback_kind, type_ids

SCOPES = {"site", "products", "listings", "videos", "contact", "linkedin", "other"}
FREQUENCIES = {"once", "hourly", "6h", "daily"}
SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")
MAX_TAGS = 3
LAST_TEST_STATUSES = {"listings", "crawled", "failed"}
LAST_SUCCESS_STATUSES = {"listings", "crawled"}
LAST_TEST_KEYS = (
    "last_test",
    "last_test_at",
    "last_test_listing_count",
    "last_test_page_count",
    "last_test_error",
    "last_success",
)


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


def _kind_values(payload: dict[str, Any]) -> list[str]:
    raw = payload.get("kinds")
    items: list[str] = []
    if isinstance(raw, str):
        items = [part.strip() for part in raw.replace(",", "\n").splitlines()]
    elif isinstance(raw, list):
        items = [str(item).strip() for item in raw]
    if not items:
        kind = str(payload.get("kind") or "").strip()
        if kind:
            items = [kind]
    return items


def normalize_kinds(payload: dict[str, Any]) -> list[str]:
    known = type_ids()
    cleaned: list[str] = []
    seen: set[str] = set()
    unknown = False
    for item in _kind_values(payload):
        kind = item.strip().lower()
        if not kind or kind in seen:
            continue
        if kind not in known:
            unknown = True
            continue
        seen.add(kind)
        cleaned.append(kind)
    if unknown and not cleaned:
        raise ValueError("Choose a managed tag")
    if len(cleaned) > MAX_TAGS:
        raise ValueError("Use up to 3 tags")
    return cleaned or [fallback_kind()]


def normalize_site(payload: dict[str, Any], *, existing_ids: set[str], site_id: str = "") -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Enter a site name")
    kinds = normalize_kinds(payload)
    kind = kinds[0]
    url = public_url(str(payload.get("url") or ""))
    crawl_raw = str(payload.get("crawl_url") or "").strip()
    crawl_url = public_url(crawl_raw) if crawl_raw else url
    scope = str(payload.get("scope") or "site").strip().lower()
    if scope not in SCOPES:
        raise ValueError("Scope must be site, products, listings, videos, contact, linkedin, or other")
    frequency = str(payload.get("frequency") or "once").strip().lower()
    if frequency not in FREQUENCIES:
        raise ValueError("Frequency must be once, hourly, 6h, or daily")
    try:
        pause_seconds = float(payload.get("pause_seconds", 3))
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
        "kinds": kinds,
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
        "group": normalize_group_id(payload.get("group")),
        "display_photo": True if payload.get("display_photo") is None else bool(payload.get("display_photo")),
        "bypass": bool(payload.get("bypass")),
    }


def normalize_group_id(value: Any) -> str:
    group = str(value or "").strip().lower()
    if not group or group == "all" or not SAFE_ID.match(group):
        return ""
    return group


def ensure_group(group_id: str) -> str:
    group = normalize_group_id(group_id)
    if not group:
        return ""
    from crawler.groups import get_group

    if not get_group(group):
        raise ValueError("Choose a saved group")
    return group


def copy_last_test(site: dict[str, Any], raw: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return site
    status = str(raw.get("last_test") or "").strip().lower()
    if status not in LAST_TEST_STATUSES:
        return site
    site["last_test"] = status
    tested_at = str(raw.get("last_test_at") or "").strip()
    if tested_at:
        site["last_test_at"] = tested_at[:40]
    try:
        site["last_test_listing_count"] = max(0, int(raw.get("last_test_listing_count") or 0))
    except (TypeError, ValueError):
        site["last_test_listing_count"] = 0
    try:
        site["last_test_page_count"] = max(0, int(raw.get("last_test_page_count") or 0))
    except (TypeError, ValueError):
        site["last_test_page_count"] = 0
    error = str(raw.get("last_test_error") or "").strip()
    if error:
        site["last_test_error"] = error[:300]
    success = str(raw.get("last_success") or "").strip().lower()
    if success in LAST_SUCCESS_STATUSES:
        site["last_success"] = success
    elif status in LAST_SUCCESS_STATUSES:
        site["last_success"] = status
    return site


def classify_site_test(
    *,
    listing_count: int = 0,
    page_count: int = 0,
    site_unreachable: bool = False,
    blocked: bool = False,
    errors: list[Any] | None = None,
) -> str:
    listings = max(0, int(listing_count or 0))
    pages = max(0, int(page_count or 0))
    if listings > 0:
        return "listings"
    messages = " ".join(str(item.get("message") if isinstance(item, dict) else item) for item in (errors or []))
    login_wall = bool(
        re.search(
            r"requires a login|login wall|sign[- ]?in required|please log in|please sign in",
            messages,
            re.I,
        )
    )
    if pages > 0 and not site_unreachable and not login_wall:
        return "crawled"
    if blocked or site_unreachable or login_wall or pages <= 0:
        return "failed"
    return "failed"


def _seed_sites() -> list[dict[str, Any]]:
    config = _load_sources(DEFAULT_SOURCES)
    items: list[dict[str, Any]] = []
    for source in config.get("sources") or []:
        if not isinstance(source, dict) or source.get("kind") == "smoke":
            continue
        kind = str(source.get("kind") or "").strip().lower()
        payload = {
            **source,
            "kind": kind if kind in type_ids() else fallback_kind(),
            "kinds": [kind if kind in type_ids() else fallback_kind()],
            "scope": "site",
            "pause_seconds": 3,
            "frequency": "once",
            "crawl_limit": 8,
        }
        items.append(
            normalize_site(
                payload,
                existing_ids={item["id"] for item in items},
                site_id=str(source.get("id") or ""),
            )
        )
    return _attach_example_groups(items)


def _attach_example_groups(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fresh install: file real-estate examples (e.g. Zillow) under a
    "Listings" group so the app has ready-to-test content out of the box."""
    examples = [site for site in items if "real-estate" in (site.get("kinds") or [])]
    if not examples:
        return items
    from crawler.groups import create_group, get_group

    if not get_group("listings"):
        try:
            create_group({"name": "Listings", "id": "listings"})
        except ValueError:
            return items
    if get_group("listings"):
        for site in examples:
            site["group"] = "listings"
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
    migrated = False
    scope_default_migrated = isinstance(payload, dict) and payload.get("scope_default") == "site"
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        try:
            site = normalize_site(raw, existing_ids=seen, site_id=str(raw.get("id") or ""))
        except ValueError:
            try:
                site = normalize_site(
                    {**raw, "kinds": [], "kind": fallback_kind()},
                    existing_ids=seen,
                    site_id=str(raw.get("id") or ""),
                )
            except ValueError:
                continue
        if site["id"] in seen:
            continue
        if raw.get("kinds") != site["kinds"] or raw.get("kind") != site["kind"]:
            migrated = True
        if not scope_default_migrated and site.get("scope") == "listings":
            site["scope"] = "site"
            migrated = True
        if "display_photo" not in raw:
            site["display_photo"] = True
            migrated = True
        copy_last_test(site, raw)
        seen.add(site["id"])
        items.append(site)
    if migrated or not scope_default_migrated:
        save_sites(items)
    return items


def save_sites(items: list[dict[str, Any]]) -> None:
    write_json(sites_path(), {"sites": items, "scope_default": "site"})


def list_sites() -> list[dict[str, Any]]:
    return load_sites()


def get_site(site_id: str) -> dict[str, Any] | None:
    return next((item for item in load_sites() if item["id"] == site_id), None)


def create_site(payload: dict[str, Any]) -> dict[str, Any]:
    items = load_sites()
    site = normalize_site(payload, existing_ids={item["id"] for item in items})
    site["group"] = ensure_group(site.get("group") or "")
    items.append(site)
    save_sites(items)
    return site


def update_site(site_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    items = load_sites()
    index = next((i for i, item in enumerate(items) if item["id"] == site_id), None)
    if index is None:
        raise KeyError(site_id)
    others = {item["id"] for item in items if item["id"] != site_id}
    incoming = dict(payload)
    if incoming.get("group") is None:
        incoming["group"] = items[index].get("group") or ""
    site = normalize_site(incoming, existing_ids=others, site_id=site_id)
    site["group"] = ensure_group(site.get("group") or "")
    copy_last_test(site, items[index])
    items[index] = site
    save_sites(items)
    return site


def assign_site_group(site_id: str, group_id: str) -> dict[str, Any]:
    chosen = ensure_group(group_id)
    path = sites_path()
    if not path.exists():
        raise KeyError(site_id)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Could not update the site group") from exc
    raw_items = payload.get("sites") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        raise ValueError("Could not update the site group")
    found = False
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        if str(raw.get("id") or "") != site_id:
            continue
        raw["group"] = chosen
        found = True
        break
    if not found:
        raise KeyError(site_id)
    write_json(path, payload if isinstance(payload, dict) else {"sites": raw_items, "scope_default": "site"})
    site = get_site(site_id)
    if not site:
        raise KeyError(site_id)
    return site


def unassign_group(group_id: str) -> int:
    chosen = normalize_group_id(group_id)
    if not chosen:
        return 0
    path = sites_path()
    if not path.exists():
        return 0
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Could not update sites for the deleted group") from exc
    raw_items = payload.get("sites") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        raise ValueError("Could not update sites for the deleted group")
    moved = 0
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        if normalize_group_id(raw.get("group")) != chosen:
            continue
        raw["group"] = ""
        moved += 1
    if moved:
        write_json(path, payload if isinstance(payload, dict) else {"sites": raw_items, "scope_default": "site"})
    return moved


def record_site_test(
    site_id: str,
    *,
    status: str,
    listing_count: int = 0,
    page_count: int = 0,
    error: str = "",
    tested_at: str = "",
) -> dict[str, Any] | None:
    chosen = str(status or "").strip().lower()
    if chosen not in LAST_TEST_STATUSES:
        raise ValueError("Test status must be listings, crawled, or failed")
    items = load_sites()
    index = next((i for i, item in enumerate(items) if item["id"] == site_id), None)
    if index is None:
        return None
    site = dict(items[index])
    previous_success = str(site.get("last_success") or site.get("last_test") or "").strip().lower()
    site["last_test"] = chosen
    site["last_test_at"] = (tested_at or "").strip()[:40]
    site["last_test_listing_count"] = max(0, int(listing_count or 0))
    site["last_test_page_count"] = max(0, int(page_count or 0))
    clean_error = str(error or "").strip()[:300]
    if clean_error:
        site["last_test_error"] = clean_error
    else:
        site.pop("last_test_error", None)
    if chosen in LAST_SUCCESS_STATUSES:
        site["last_success"] = chosen
    elif previous_success in LAST_SUCCESS_STATUSES:
        site["last_success"] = previous_success
    items[index] = site
    save_sites(items)
    return site


def reassign_kind(old_kind: str, new_kind: str) -> int:
    path = sites_path()
    if not path.exists():
        return 0
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Could not update sites for the deleted type") from exc
    raw_items = payload.get("sites") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        raise ValueError("Could not update sites for the deleted type")
    moved = 0
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        kinds = [str(item).strip().lower() for item in (raw.get("kinds") or []) if str(item).strip()]
        if not kinds:
            kind = str(raw.get("kind") or "").strip().lower()
            kinds = [kind] if kind else []
        if old_kind not in kinds and str(raw.get("kind") or "").strip().lower() != old_kind:
            continue
        next_kinds = [item for item in kinds if item != old_kind]
        if not next_kinds:
            next_kinds = [new_kind]
        next_kinds = next_kinds[:MAX_TAGS]
        raw["kinds"] = next_kinds
        raw["kind"] = next_kinds[0]
        moved += 1
    if moved:
        write_json(path, {"sites": raw_items} if isinstance(payload, dict) else raw_items)
    return moved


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
