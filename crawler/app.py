"""Local HTTP API for Ultra - Web Crawler."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from crawler import __version__
from crawler.client import api_url, make_client
from crawler.export import EXPORTERS, export_filename
from crawler.extract import merge_listing_fields
from crawler.listings import harvest_source, resolve_source
from crawler.groups import create_group, delete_group, get_group, list_groups, update_group
from crawler.sites import (
    assign_site_group,
    catalog_config,
    classify_site_test,
    create_site,
    delete_site,
    get_site,
    list_sites,
    load_sites,
    public_url,
    record_site_test,
    save_sites,
    update_site,
)
from crawler.store import new_run_dir, project_root, runs_dir, write_json
from crawler.types import create_type, delete_type, get_type, list_types, update_type

FREQUENCY_HOURS = {
    "once": 0,
    "hourly": 1,
    "6h": 6,
    "daily": 24,
}
FAVICON_CACHE: dict[str, tuple[bytes, str, float]] = {}
FAVICON_TTL = 86400
MAX_FAVICON_BYTES = 256_000
MAX_HTML_BYTES = 200_000
ICON_LINK = re.compile(r"<link\b[^>]*>", re.I)
ICON_REL = re.compile(r"""rel=["'][^"']*icon[^"']*["']""", re.I)
ICON_HREF = re.compile(r"""href=["']([^"']+)["']""", re.I)


def _config() -> dict[str, Any]:
    return catalog_config()

UI_DIR = Path(__file__).resolve().parent / "desktop_ui"


class CrawlRequest(BaseModel):
    url: str
    site_id: str = Field(default="", max_length=64)
    crawl_limit: int = Field(default=8, ge=0, le=40)
    detail_limit: int = Field(default=40, ge=0, le=200)
    map_limit: int = Field(default=40, ge=1, le=200)
    scope: str = Field(default="site")
    intent: str = Field(default="", max_length=200)
    pause_seconds: float = Field(default=3, ge=0, le=30)
    frequency: str = Field(default="once")
    skip_crawled: bool = False
    scope_override: bool = False
    bypass: bool = False

    @field_validator("scope")
    @classmethod
    def known_scope(cls, value: str) -> str:
        scope = value.strip().lower()
        if scope not in {"site", "products", "listings", "videos", "contact", "linkedin", "other"}:
            raise ValueError("Scope must be site, products, listings, videos, contact, linkedin, or other")
        return scope

    @field_validator("frequency")
    @classmethod
    def known_frequency(cls, value: str) -> str:
        frequency = value.strip().lower()
        if frequency not in FREQUENCY_HOURS:
            raise ValueError("Frequency must be once, hourly, 6h, or daily")
        return frequency

    @field_validator("url")
    @classmethod
    def public_http_url(cls, value: str) -> str:
        raw = value.strip()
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

    @field_validator("site_id")
    @classmethod
    def clean_site_id(cls, value: str) -> str:
        return str(value or "").strip().lower()


class TypeRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("Enter a type name")
        if len(name) > 40:
            raise ValueError("Type name must be 40 characters or fewer")
        return name


class GroupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("Enter a group name")
        if len(name) > 40:
            raise ValueError("Group name must be 40 characters or fewer")
        return name


class SiteRequest(BaseModel):
    name: str
    kind: str = ""
    kinds: list[str] = Field(default_factory=list)
    url: str
    crawl_url: str = ""
    listing_patterns: list[str] | str = Field(default_factory=list)
    include_paths: list[str] | str = Field(default_factory=list)
    exclude_paths: list[str] | str = Field(default_factory=list)
    scope: str = "site"
    intent: str = Field(default="", max_length=200)
    pause_seconds: float = Field(default=3, ge=0, le=30)
    frequency: str = "once"
    crawl_limit: int = Field(default=8, ge=1, le=40)
    group: str | None = None
    display_photo: bool = True
    bypass: bool = False


class SiteGroupRequest(BaseModel):
    group: str = ""


class RunState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.stop = threading.Event()
        self.run_id = ""
        self.phase = "idle"
        self.url = ""
        self.source: dict[str, Any] = {}
        self.started_at = ""
        self.events: list[dict[str, Any]] = []
        self.pages: list[dict[str, Any]] = []
        self.listings: list[dict[str, Any]] = []
        self.discovered: list[str] = []
        self.errors: list[dict[str, Any]] = []
        self.emails: list[str] = []
        self.phones: list[str] = []
        self.page_docs: dict[str, dict[str, Any]] = {}
        self.subscribers: list[asyncio.Queue[dict[str, Any] | None]] = []
        self.loop: asyncio.AbstractEventLoop | None = None
        self.summary: dict[str, Any] = {}
        self.options: dict[str, Any] = {}
        self.schedule_payload: CrawlRequest | None = None
        self.next_run: float | None = None

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "running": self.running,
                "run_id": self.run_id,
                "phase": self.phase,
                "url": self.url,
                "source": {
                    "id": self.source.get("id"),
                    "name": self.source.get("name"),
                    "kind": self.source.get("kind"),
                },
                "started_at": self.started_at,
                "pages": list(self.pages),
                "listings": list(self.listings),
                "discovered": list(self.discovered),
                "errors": list(self.errors),
                "emails": list(self.emails),
                "phones": list(self.phones),
                "events": list(self.events[-200:]),
                "summary": dict(self.summary),
                "options": dict(self.options),
                "schedule": {
                    "frequency": (self.schedule_payload.frequency if self.schedule_payload else "once"),
                    "next_run": self.next_run,
                },
                "stats": {
                    "pages": len(self.pages),
                    "listings": len(self.listings),
                    "discovered": len(self.discovered),
                    "errors": len(self.errors),
                    "contacts": len(self.emails) + len(self.phones),
                },
            }


state = RunState()
app = FastAPI(title="Ultra - Web Crawler", version=__version__, docs_url=None, redoc_url=None)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _stamp(event: dict[str, Any]) -> dict[str, Any]:
    payload = dict(event)
    payload.setdefault("ts", _now())
    return payload


def _broadcast(event: dict[str, Any]) -> None:
    payload = _stamp(event)
    with state.lock:
        state.events.append(payload)
        queues = list(state.subscribers)
        loop = state.loop
    if loop is None:
        return
    for queue in queues:
        loop.call_soon_threadsafe(queue.put_nowait, payload)


def _handle_event(event: dict[str, Any]) -> None:
    kind = event.get("type")
    with state.lock:
        if kind == "status":
            state.phase = str(event.get("phase") or state.phase)
        elif kind == "page":
            page = event.get("page") or {}
            url = page.get("url")
            if url and not any(item.get("url") == url for item in state.pages):
                state.pages.append(page)
        elif kind == "listing":
            listing = event.get("listing") or {}
            url = listing.get("url")
            existing = next((item for item in state.listings if item.get("url") == url), None)
            if existing is None:
                state.listings.append(listing)
            else:
                merge_listing_fields(existing, listing)
                for key, value in listing.items():
                    if key in {"url"}:
                        continue
                    if value and not existing.get(key):
                        existing[key] = value
        elif kind == "contacts":
            emails = [str(item) for item in (event.get("emails") or []) if item]
            phones = [str(item) for item in (event.get("phones") or []) if item]
            for email in emails:
                if email not in state.emails:
                    state.emails.append(email)
            for phone in phones:
                if phone not in state.phones:
                    state.phones.append(phone)
        elif kind == "discovered":
            href = str(event.get("url") or "")
            if href and href not in state.discovered:
                state.discovered.append(href)
        elif kind == "error":
            state.errors.append(
                {
                    "stage": str(event.get("stage") or "run"),
                    "message": str(event.get("message") or "unknown error"),
                    "blocked": bool(event.get("blocked")),
                    "site_unreachable": bool(event.get("site_unreachable")),
                }
            )
            state.phase = "error"
        elif kind == "done":
            state.phase = "stopped" if event.get("stopped") else "done"
            state.running = False
            state.summary = {
                "ok": event.get("ok"),
                "listing_count": event.get("listing_count"),
                "page_count": event.get("page_count"),
                "error_count": event.get("error_count"),
                "stopped": event.get("stopped"),
                "blocked": bool(event.get("site_unreachable") or event.get("blocked")),
                "site_unreachable": bool(event.get("site_unreachable")),
                "message": event.get("message"),
            }
        source = dict(state.source)
        listing_count = int(event.get("listing_count") or len(state.listings) or 0)
        page_count = int(event.get("page_count") or len(state.pages) or 0)
        errors = list(state.errors)
        unreachable = bool(event.get("site_unreachable") or state.summary.get("site_unreachable"))
        blocked = bool(event.get("blocked") or state.summary.get("blocked") or unreachable)
    if kind == "done":
        try:
            _persist_site_test(
                source,
                {
                    "listing_count": listing_count,
                    "page_count": page_count,
                    "errors": errors,
                    "blocked": blocked,
                    "site_unreachable": unreachable,
                },
            )
        except (OSError, ValueError, KeyError):
            pass
    _broadcast(event)


def _saved_site_id(source: dict[str, Any] | None) -> str:
    site_id = str((source or {}).get("id") or "").strip()
    if not site_id or site_id == "custom":
        return ""
    return site_id if get_site(site_id) else ""


def _first_error_message(errors: list[Any] | None, fallback: str = "") -> str:
    for item in errors or []:
        if isinstance(item, dict):
            message = str(item.get("message") or "").strip()
        else:
            message = str(item or "").strip()
        if message:
            return message[:300]
    return str(fallback or "").strip()[:300]


def _persist_site_test(source: dict[str, Any] | None, result: dict[str, Any] | None, *, error: str = "") -> None:
    site_id = _saved_site_id(source)
    if not site_id:
        return
    payload = result or {}
    listing_count = int(payload.get("listing_count") or 0)
    page_count = int(payload.get("page_count") or 0)
    errors = payload.get("errors") or []
    status = classify_site_test(
        listing_count=listing_count,
        page_count=page_count,
        site_unreachable=bool(payload.get("site_unreachable")),
        blocked=bool(payload.get("blocked") or payload.get("site_unreachable")),
        errors=errors if errors else ([{"message": error}] if error else []),
    )
    record_site_test(
        site_id,
        status=status,
        listing_count=listing_count,
        page_count=page_count,
        error="" if status == "listings" else _first_error_message(errors, error),
        tested_at=_now(),
    )


def _site_for_url(url: str) -> dict[str, Any] | None:
    host = _site_host(url)
    needle = str(url or "").strip().rstrip("/")
    for site in list_sites():
        home = str(site.get("url") or "").strip().rstrip("/")
        crawl = str(site.get("crawl_url") or site.get("url") or "").strip().rstrip("/")
        if needle and needle in {home, crawl}:
            return site
        if host and host == _site_host(crawl or home):
            return site
    return None


def _source_for_crawl(payload: CrawlRequest) -> dict[str, Any]:
    site = get_site(payload.site_id) if payload.site_id else _site_for_url(payload.url)
    if payload.site_id and not site:
        raise HTTPException(status_code=404, detail="Site not found")
    if site:
        source = dict(site)
        source["url"] = payload.url or str(site.get("crawl_url") or site.get("url") or "")
        source["crawl_url"] = payload.url or str(site.get("crawl_url") or site.get("url") or "")
        return source
    return resolve_source(payload.url, _config())


def _resolved_crawl_scope(payload: CrawlRequest, source: dict[str, Any]) -> tuple[str, str]:
    if _saved_site_id(source) and not payload.scope_override:
        return str(source.get("scope") or "site"), str(source.get("intent") or payload.intent or "")
    return payload.scope, payload.intent


def _run_harvest(payload: CrawlRequest) -> None:
    # Every step lives inside the try: this runs on a background thread, and
    # an exception in setup used to escape past except/finally, killing the
    # thread silently and leaving state.running stuck True forever (the
    # "crawler running for 9 hours" hang).
    source: dict[str, Any] = {}
    try:
        config = _config()
        defaults = config.get("defaults") or {}
        with state.lock:
            source = dict(state.source) if state.source else _source_for_crawl(payload)
            options = dict(state.options)
        timeout_ms = int(defaults.get("timeout_ms", 60000))
        # Pre-flight: a previous crash may have left the engine down. Revive
        # it before the first scrape instead of failing every page.
        from crawler.client import engine_healthy, restart_local_engine

        if not engine_healthy(timeout=1.5):
            _handle_event(
                {"type": "log", "level": "warn", "message": "Engine offline, restarting Firecrawl Local"}
            )
            if not restart_local_engine():
                _handle_event(
                    {
                        "type": "error",
                        "stage": "engine",
                        "message": "Firecrawl Local engine is offline and could not be restarted.",
                        "blocked": False,
                    }
                )
        client = make_client(timeout=max(75.0, timeout_ms / 1000 + 15))
        scope, intent = _resolved_crawl_scope(payload, source)
        result = harvest_source(
            client,
            source,
            defaults,
            timeout_ms,
            payload.crawl_limit,
            (
                max(payload.map_limit, payload.crawl_limit, 40)
                if payload.skip_crawled
                else payload.map_limit
            ),
            on_event=_handle_event,
            should_stop=state.stop.is_set,
            options={
                "scope": options.get("scope") or scope,
                "intent": options.get("intent") if "intent" in options else intent,
                "pause_seconds": payload.pause_seconds,
                "skip_crawled": payload.skip_crawled,
                "bypass": bool(payload.bypass) or bool(source.get("bypass")),
                "detail_limit": payload.detail_limit,
            },
        )
        page_docs = result.pop("_page_docs", {})
        with state.lock:
            state.page_docs = page_docs
            summary = dict(state.summary)
        result["site_unreachable"] = bool(summary.get("site_unreachable") or result.get("site_unreachable"))
        result["blocked"] = bool(summary.get("blocked") or result.get("blocked"))
        try:
            _persist_site_test(source, result)
        except (OSError, ValueError, KeyError):
            pass
        try:
            run_dir = new_run_dir()
            write_json(
                run_dir / f"{source['id']}.desktop.json",
                {key: value for key, value in result.items() if not key.startswith("_")},
            )
            from crawler.index import index_run_dir

            index_run_dir(run_dir)
        except OSError:
            pass
    except Exception as exc:  # noqa: BLE001
        from crawler.listings import looks_blocked

        blocked = looks_blocked(str(exc))
        _handle_event(
            {
                "type": "error",
                "stage": "run",
                "message": str(exc),
                "blocked": blocked,
                "site_unreachable": blocked,
            }
        )
        _handle_event(
            {
                "type": "done",
                "ok": False,
                "listing_count": 0,
                "page_count": 0,
                "error_count": 1,
                "stopped": state.stop.is_set(),
                "blocked": blocked,
                "site_unreachable": blocked,
            }
        )
        try:
            _persist_site_test(
                source,
                {
                    "listing_count": 0,
                    "page_count": 0,
                    "errors": [str(exc)],
                    "blocked": blocked,
                    "site_unreachable": blocked,
                },
                error=str(exc),
            )
        except (OSError, ValueError, KeyError):
            pass
    finally:
        hours = FREQUENCY_HOURS.get(payload.frequency, 0)
        with state.lock:
            state.running = False
            if state.phase not in {"done", "stopped", "error"}:
                state.phase = "idle"
            if hours and not state.stop.is_set():
                state.schedule_payload = payload
                state.next_run = time.time() + hours * 3600
            elif payload.frequency == "once":
                state.schedule_payload = None
                state.next_run = None


def _scheduler_loop() -> None:
    while True:
        time.sleep(5)
        payload: CrawlRequest | None = None
        with state.lock:
            if (
                state.schedule_payload
                and state.next_run
                and time.time() >= state.next_run
                and not state.running
            ):
                payload = state.schedule_payload
                state.next_run = None
        if payload is not None:
            try:
                start_crawl(payload)
            except HTTPException:
                with state.lock:
                    state.next_run = time.time() + 60


def _license_revalidate_loop() -> None:
    """Weekly license re-check: shortly after startup (in case the last
    check is overdue), then every 6 hours the revalidate call decides if a
    7-day check is due."""
    delay = 60.0
    while True:
        time.sleep(delay)
        delay = 6 * 3600
        try:
            from crawler import license as lic

            lic.weekly_revalidate()
        except Exception:  # noqa: BLE001
            pass


@app.on_event("startup")
async def _remember_loop() -> None:
    state.loop = asyncio.get_running_loop()
    threading.Thread(target=_scheduler_loop, daemon=True).start()
    threading.Thread(target=_license_revalidate_loop, daemon=True).start()
    try:
        from crawler.index import sync_loop

        threading.Thread(target=sync_loop, daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


@app.get("/api/health")
def health() -> dict[str, Any]:
    engine: dict[str, Any] = {"ok": False, "url": api_url()}
    try:
        response = httpx.get(f"{api_url()}/health", timeout=3.0)
        payload = response.json() if response.content else {}
        engine = {
            "ok": response.is_success,
            "url": api_url(),
            "status": payload.get("status") if isinstance(payload, dict) else None,
            "engine": payload.get("engine") if isinstance(payload, dict) else None,
            "version": payload.get("version") if isinstance(payload, dict) else None,
        }
    except httpx.HTTPError as exc:
        engine["error"] = str(exc)
    snap = state.snapshot()
    return {"ok": engine["ok"], "version": __version__, "engine": engine, "run": snap}


@app.get("/api/types")
def types() -> dict[str, Any]:
    try:
        return {"types": list_types()}
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/types/{type_id}")
def read_type(type_id: str) -> dict[str, Any]:
    item = get_type(type_id)
    if not item:
        raise HTTPException(status_code=404, detail="Type not found")
    return item


@app.post("/api/types")
def add_type(payload: TypeRequest) -> dict[str, Any]:
    try:
        return create_type(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/api/types/{type_id}")
def edit_type(type_id: str, payload: TypeRequest) -> dict[str, Any]:
    try:
        return update_type(type_id, payload.model_dump())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Type not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/types/{type_id}")
def remove_type(type_id: str) -> dict[str, Any]:
    try:
        return delete_type(type_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Type not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/groups")
def groups() -> dict[str, Any]:
    try:
        return {"groups": list_groups()}
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/groups/{group_id}")
def read_group(group_id: str) -> dict[str, Any]:
    item = get_group(group_id)
    if not item:
        raise HTTPException(status_code=404, detail="Group not found")
    return item


@app.post("/api/groups")
def add_group(payload: GroupRequest) -> dict[str, Any]:
    try:
        return create_group(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/api/groups/{group_id}")
def edit_group(group_id: str, payload: GroupRequest) -> dict[str, Any]:
    try:
        return update_group(group_id, payload.model_dump())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Group not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/groups/{group_id}")
def remove_group(group_id: str) -> dict[str, Any]:
    try:
        return delete_group(group_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Group not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/sources")
def sources() -> dict[str, Any]:
    return {"sources": list_sites()}


@app.get("/api/sources/{site_id}")
def read_source(site_id: str) -> dict[str, Any]:
    site = get_site(site_id)
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    return site


@app.get("/api/sources/{site_id}/last-run")
def read_source_last_run(site_id: str) -> dict[str, Any]:
    site = get_site(site_id)
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    return last_run_payload(site)


@app.put("/api/sources/{site_id}/group")
def assign_source_group(site_id: str, payload: SiteGroupRequest) -> dict[str, Any]:
    try:
        return assign_site_group(site_id, payload.group)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Site not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/sources")
def add_source(payload: SiteRequest) -> dict[str, Any]:
    try:
        return create_site(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/api/sources/{site_id}")
def edit_source(site_id: str, payload: SiteRequest) -> dict[str, Any]:
    try:
        return update_site(site_id, payload.model_dump())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Site not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/sources/{site_id}")
def remove_source(site_id: str) -> dict[str, Any]:
    try:
        delete_site(site_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Site not found") from exc
    return {"ok": True, "id": site_id}


def _site_host(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def _normalize_run_errors(errors: Any) -> list[Any]:
    rows: list[Any] = []
    for item in errors or []:
        if isinstance(item, dict):
            rows.append(item)
        elif str(item or "").strip():
            rows.append({"message": str(item).strip(), "stage": "run"})
    return rows


def _iter_saved_runs() -> list[tuple[float, str, dict[str, Any], str]]:
    root = runs_dir()
    if not root.exists():
        return []
    rows: list[tuple[float, str, dict[str, Any], str]] = []
    for folder in root.iterdir():
        if not folder.is_dir():
            continue
        try:
            stamp = folder.stat().st_mtime
        except OSError:
            continue
        seen: set[str] = set()
        for pattern in ("*.desktop.json", "*.listings.json"):
            for path in folder.glob(pattern):
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not isinstance(payload, dict):
                    continue
                file_id = str(payload.get("id") or path.name.split(".", 1)[0]).strip()
                key = f"{folder.name}:{file_id}"
                if not file_id or key in seen:
                    continue
                seen.add(key)
                rows.append((stamp, file_id, payload, folder.name))
    rows.sort(key=lambda item: item[0], reverse=True)
    return rows


def _errors_cleared_path() -> Path:
    return runs_dir().parent / "errors_cleared.json"


def _load_errors_cleared() -> dict[str, float]:
    path = _errors_cleared_path()
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    rows = payload.get("cleared") if isinstance(payload, dict) else None
    if not isinstance(rows, dict):
        return {}
    out: dict[str, float] = {}
    for key, value in rows.items():
        try:
            out[str(key)] = float(value)
        except (TypeError, ValueError):
            continue
    return out


def _latest_runs_by_site() -> tuple[
    dict[str, tuple[float, dict[str, Any], str]],
    dict[str, tuple[float, dict[str, Any], str]],
]:
    latest_by_id: dict[str, tuple[float, dict[str, Any], str]] = {}
    latest_by_host: dict[str, tuple[float, dict[str, Any], str]] = {}
    for stamp, file_id, payload, folder in _iter_saved_runs():
        if file_id and file_id not in latest_by_id:
            latest_by_id[file_id] = (stamp, payload, folder)
        host = _site_host(str(payload.get("start_url") or payload.get("url") or ""))
        if host and host not in latest_by_host:
            latest_by_host[host] = (stamp, payload, folder)
    return latest_by_id, latest_by_host


def _chosen_run_for_site(
    site: dict[str, Any],
    latest_by_id: dict[str, tuple[float, dict[str, Any], str]],
    latest_by_host: dict[str, tuple[float, dict[str, Any], str]],
) -> tuple[float, dict[str, Any], str] | None:
    site_id = str(site.get("id") or "").strip()
    chosen = latest_by_id.get(site_id)
    if chosen is not None:
        return chosen
    hosts = {
        _site_host(str(site.get("url") or "")),
        _site_host(str(site.get("crawl_url") or "")),
    }
    hosts.discard("")
    for host in hosts:
        if host in latest_by_host:
            return latest_by_host[host]
    return None


def site_error_entries() -> list[dict[str, Any]]:
    """Open errors per site: latest-run errors, or the site's last test error.

    Runs older than the site's recorded clear timestamp are skipped, so
    clearing hides stale errors until the next scan produces new ones.
    """
    latest_by_id, latest_by_host = _latest_runs_by_site()
    cleared = _load_errors_cleared()
    entries: list[dict[str, Any]] = []
    for site in sorted(list_sites(), key=lambda item: str(item.get("name") or "").strip().lower()):
        site_id = str(site.get("id") or "").strip()
        if not site_id:
            continue
        name = str(site.get("name") or site.get("url") or site_id).strip()
        group = str(site.get("group") or "").strip()
        chosen = _chosen_run_for_site(site, latest_by_id, latest_by_host)
        if chosen is not None:
            stamp, payload, folder = chosen
            if stamp <= cleared.get(site_id, 0.0):
                continue
            for item in _normalize_run_errors(payload.get("errors")):
                message = str(item.get("message") or "").strip()[:300]
                if not message:
                    continue
                entries.append(
                    {
                        "site_id": site_id,
                        "site": name,
                        "group": group,
                        "message": message,
                        "stage": str(item.get("stage") or "").strip(),
                        "at": folder,
                    }
                )
            continue
        message = str(site.get("last_test_error") or "").strip()
        if message:
            entries.append(
                {
                    "site_id": site_id,
                    "site": name,
                    "group": group,
                    "message": message,
                    "stage": "last test",
                    "at": str(site.get("last_test_at") or ""),
                }
            )
    return entries


def clear_site_errors(site_ids: list[str]) -> int:
    all_ids = [str(site.get("id") or "").strip() for site in list_sites()]
    requested = [site_id for site_id in site_ids if site_id]
    targets = requested if requested else [site_id for site_id in all_ids if site_id]
    target_set = set(targets)
    cleared = _load_errors_cleared()
    now = time.time()
    for site_id in target_set:
        cleared[site_id] = now
    path = _errors_cleared_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"cleared": cleared}, indent=2), encoding="utf-8")
    items = load_sites()
    changed = False
    for item in items:
        if str(item.get("id") or "") in target_set and str(item.get("last_test_error") or "").strip():
            item.pop("last_test_error", None)
            changed = True
    if changed:
        save_sites(items)
    return len(target_set)


def last_run_payload(site: dict[str, Any]) -> dict[str, Any]:
    site_id = str(site.get("id") or "").strip()
    hosts = {
        _site_host(str(site.get("url") or "")),
        _site_host(str(site.get("crawl_url") or "")),
    }
    hosts.discard("")
    chosen: dict[str, Any] | None = None
    run_name = ""
    saved = _iter_saved_runs()
    for _stamp, file_id, payload, folder in saved:
        if file_id == site_id:
            chosen = payload
            run_name = folder
            break
    if chosen is None:
        for _stamp, _file_id, payload, folder in saved:
            start = str(payload.get("start_url") or payload.get("url") or "")
            if _site_host(start) in hosts:
                chosen = payload
                run_name = folder
                break
    start_url = str(site.get("crawl_url") or site.get("url") or "")
    if not chosen:
        return {
            "found": False,
            "id": site_id,
            "name": site.get("name") or "",
            "url": start_url,
            "running": False,
            "phase": "idle",
            "pages": [],
            "listings": [],
            "discovered": [],
            "errors": [],
            "emails": [],
            "phones": [],
            "events": [],
            "ok": False,
            "listing_count": 0,
            "page_count": 0,
        }
    pages = [page for page in (chosen.get("pages") or []) if isinstance(page, dict)]
    listings = [item for item in (chosen.get("listings") or []) if isinstance(item, dict)]
    errors = _normalize_run_errors(chosen.get("errors"))
    return {
        "found": True,
        "id": site_id,
        "name": chosen.get("name") or site.get("name") or "",
        "url": str(chosen.get("start_url") or chosen.get("url") or start_url),
        "run": run_name,
        "running": False,
        "phase": "error" if errors and not listings else "done",
        "pages": pages,
        "listings": listings,
        "discovered": [],
        "errors": errors,
        "emails": chosen.get("emails") or [],
        "phones": chosen.get("phones") or [],
        "events": [],
        "ok": bool(chosen.get("ok")),
        "listing_count": int(chosen.get("listing_count") or len(listings)),
        "page_count": int(chosen.get("page_count") or len(pages)),
        "site_unreachable": bool(chosen.get("site_unreachable")),
        "blocked": bool(chosen.get("blocked")),
        "started_at": str(site.get("last_test_at") or ""),
        "options": {
            "scope": chosen.get("scope") or site.get("scope") or "site",
            "intent": chosen.get("intent") or site.get("intent") or "",
        },
        "source": {"id": site_id, "name": site.get("name") or "", "kind": site.get("kind") or ""},
        "summary": {
            "site_unreachable": bool(chosen.get("site_unreachable")),
            "blocked": bool(chosen.get("blocked")),
        },
    }


def catalog_stats_payload() -> dict[str, int]:
    latest_by_id, latest_by_host = _latest_runs_by_site()
    pages = 0
    listings = 0
    mapped = 0
    for site in list_sites():
        chosen = _chosen_run_for_site(site, latest_by_id, latest_by_host)
        if chosen is None:
            pages += int(site.get("last_test_page_count") or 0)
            listings += int(site.get("last_test_listing_count") or 0)
            continue
        _stamp, payload, _folder = chosen
        page_rows = [page for page in (payload.get("pages") or []) if isinstance(page, dict)]
        listing_rows = [item for item in (payload.get("listings") or []) if isinstance(item, dict)]
        pages += int(payload.get("page_count") or len(page_rows))
        listings += int(payload.get("listing_count") or len(listing_rows))
        discovered = payload.get("discovered") or []
        mapped += len(discovered) if isinstance(discovered, list) else 0
    return {
        "pages": pages,
        "listings": listings,
        "mapped": mapped,
        "errors": len(site_error_entries()),
    }


def dashboard_payload() -> dict[str, Any]:
    sites: set[str] = set()
    pages = 0
    info = 0
    chars = 0
    runs = 0
    root = runs_dir()
    if root.exists():
        files = list(root.glob("*/*.desktop.json")) + list(root.glob("*/*.listings.json"))
        for path in files:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict):
                continue
            runs += 1
            host = _site_host(str(payload.get("start_url") or payload.get("url") or ""))
            if host:
                sites.add(host)
            pages += int(payload.get("page_count") or len(payload.get("pages") or []))
            info += int(payload.get("listing_count") or len(payload.get("listings") or []))
            for page in payload.get("pages") or []:
                if isinstance(page, dict):
                    chars += int(page.get("markdown_chars") or 0)
    snap = state.snapshot()
    if snap.get("running"):
        host = _site_host(str(snap.get("url") or ""))
        if host:
            sites.add(host)
        pages += int((snap.get("stats") or {}).get("pages") or 0)
        info += int((snap.get("stats") or {}).get("listings") or 0)
    catalog = catalog_stats_payload()
    return {
        "sites": len(sites),
        "pages": pages,
        "info": info,
        "chars": chars,
        "runs": runs,
        "catalog": catalog,
    }


@app.get("/api/listings")
def list_indexed_listings(
    q: str = Query(default="", max_length=200),
    site: str = Query(default="", max_length=120),
    kind: str = Query(default="", max_length=60),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    from crawler.index import query_listings

    return query_listings(q=q, site=site, kind=kind, limit=limit, offset=offset)


@app.get("/api/listings/sites")
def listing_index_sites() -> dict[str, Any]:
    from crawler.index import connect

    conn = connect()
    try:
        rows = conn.execute(
            "SELECT site, COUNT(*) AS n FROM listings GROUP BY site ORDER BY site COLLATE NOCASE"
        ).fetchall()
        return {"sites": [{"site": row["site"], "count": row["n"]} for row in rows]}
    finally:
        conn.close()


@app.get("/api/index/stats")
def index_stats() -> dict[str, Any]:
    from crawler.index import stats

    return stats()


@app.post("/api/listings/synced")
def mark_listings_synced(payload: dict[str, Any]) -> dict[str, Any]:
    from crawler.index import mark_synced

    ids = [int(i) for i in (payload.get("ids") or []) if isinstance(i, int)]
    updated = mark_synced(ids)
    return {"ok": True, "updated": updated}


@app.get("/api/errors")
def error_entries() -> dict[str, Any]:
    entries = site_error_entries()
    return {"total": len(entries), "entries": entries}


@app.post("/api/errors/clear")
def clear_errors(payload: dict[str, Any] = {}) -> dict[str, Any]:
    body = payload if isinstance(payload, dict) else {}
    site_id = str(body.get("site_id") or "").strip()
    cleared = clear_site_errors([site_id] if site_id else [])
    return {"ok": True, "cleared": cleared, "total": len(site_error_entries())}


# ---- Updates ----
# Two install modes:
#   1. git repo checkout: fetch origin, pull, uv sync, restart.
#   2. bundled .app (frozen): download the newest GitHub release DMG, swap
#      the .app bundle in place, restart. Data lives in Application Support
#      (see crawler.store.project_root), so updates never touch user data.

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_IS_GIT = (REPO_ROOT / ".git").exists()

GITHUB_RELEASES_API = (
    "https://api.github.com/repos/fabiodemelo/ultra-crawler/releases/latest"
)


def _frozen_app_path() -> Path | None:
    """Path of the .app bundle containing the running executable (frozen only)."""
    if not getattr(sys, "frozen", False):
        return None
    path = Path(sys.executable).resolve()
    for part in (path, *path.parents):
        if part.suffix == ".app":
            return part
    return None


# The repo is private, so unauthenticated GitHub API calls 404. The public
# update feed on demelos.com (server/api/lib/releases.php) lists the newest
# DMG in the public web root; GitHub is only a fallback if it goes public.
DEMELOS_RELEASES_API = "https://www.demelos.com/tools/ultracrawler/api/v1/releases/latest"


def _release_latest() -> dict[str, Any] | None:
    """Newest published release: version, tag, and its .dmg download URL."""
    try:
        resp = httpx.get(DEMELOS_RELEASES_API, timeout=20, follow_redirects=True)
        resp.raise_for_status()
        data = resp.json()
        version = str(data.get("version") or "").strip()
        if version and str(data.get("dmg_url") or "").startswith("http"):
            return {"version": version, "tag": data.get("tag") or f"v{version}", "dmg_url": data["dmg_url"]}
    except (httpx.HTTPError, ValueError):
        pass
    try:
        resp = httpx.get(
            GITHUB_RELEASES_API,
            timeout=20,
            follow_redirects=True,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "Ultra-Web-Crawler"},
        )
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, ValueError):
        return None
    tag = str(data.get("tag_name") or "").lstrip("v")
    dmg_url = ""
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "")
        if name.lower().endswith(".dmg"):
            dmg_url = str(asset.get("browser_download_url") or "")
            break
    return {"version": tag, "tag": data.get("tag_name"), "dmg_url": dmg_url}


def _git(*args: str, timeout: int = 90) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=timeout,
    )


def _remote_version() -> str:
    """Version declared in pyproject.toml on origin/main (after a fetch)."""
    show = _git("show", "origin/main:pyproject.toml")
    if show.returncode != 0:
        return ""
    match = re.search(r'^version = "([^"]+)"', show.stdout, re.M)
    return match.group(1) if match else ""


@app.get("/api/update/check")
def update_check() -> dict[str, Any]:
    if not REPO_IS_GIT:
        # Bundled app: compare against the newest GitHub release.
        release = _release_latest()
        if not release or not release["version"]:
            return {"ok": True, "repo": False, "available": False, "version": __version__}
        def _ver_tuple(text: str) -> tuple[int, ...]:
            try:
                return tuple(int(part) for part in str(text).lstrip("v").split(".") if part.isdigit())
            except (TypeError, ValueError):
                return (0,)

        return {
            "ok": True,
            "repo": True,
            "mode": "release",
            "available": _ver_tuple(release["version"]) > _ver_tuple(__version__),
            "version": __version__,
            "remote_version": release["version"],
        }
    fetch = _git("fetch", "origin", "main", timeout=60)
    if fetch.returncode != 0:
        return {
            "ok": True,
            "repo": True,
            "available": False,
            "version": __version__,
            "error": fetch.stderr.strip()[:200],
        }
    local_sha = _git("rev-parse", "HEAD").stdout.strip()
    remote_sha = _git("rev-parse", "origin/main").stdout.strip()
    remote_version = _remote_version()
    return {
        "ok": True,
        "repo": True,
        "available": bool(remote_sha and remote_sha != local_sha),
        "version": __version__,
        "local_sha": local_sha[:10],
        "remote_sha": remote_sha[:10],
        "remote_version": remote_version,
    }


def _release_apply() -> dict[str, Any]:
    """Install the newest release DMG over the running .app bundle."""
    release = _release_latest()
    if not release or not release["version"]:
        raise HTTPException(status_code=500, detail="Could not reach GitHub releases.")
    if not release["dmg_url"]:
        raise HTTPException(
            status_code=500,
            detail=f"Release {release['tag']} has no .dmg asset.",
        )
    work = project_root() / "data" / "updates"
    work.mkdir(parents=True, exist_ok=True)
    dmg = work / Path(urlparse(release["dmg_url"]).path).name
    try:
        with httpx.stream(
            "GET", release["dmg_url"], timeout=300, follow_redirects=True
        ) as resp:
            resp.raise_for_status()
            with open(dmg, "wb") as handle:
                for chunk in resp.iter_bytes():
                    handle.write(chunk)
    except httpx.HTTPError as error:
        raise HTTPException(status_code=500, detail=f"DMG download failed: {error}")

    attach = subprocess.run(
        ["hdiutil", "attach", "-nobrowse", "-plist", str(dmg)],
        capture_output=True, text=True, timeout=180,
    )
    if attach.returncode != 0:
        raise HTTPException(
            status_code=500, detail=f"hdiutil attach failed: {attach.stderr.strip()[:200]}"
        )
    mount = ""
    try:
        plist = plistlib.loads(attach.stdout.encode("utf-8"))
        for image in plist.get("images", []):
            for entity in image.get("system-entities", []):
                if entity.get("mount-point"):
                    mount = str(entity["mount-point"])
    except ValueError:
        mount = ""
    if not mount:
        subprocess.run(["hdiutil", "detach", str(dmg), "-quiet"], capture_output=True)
        raise HTTPException(status_code=500, detail="DMG mounted but no volume found.")
    try:
        src_app = Path(mount) / "Ultra - Web Crawler.app"
        dest_app = _frozen_app_path()
        if not src_app.exists():
            raise HTTPException(status_code=500, detail="DMG has no app bundle inside.")
        if not dest_app:
            raise HTTPException(status_code=500, detail="Could not locate the running app.")
        prev = dest_app.with_name(".Ultra - Web Crawler.previous.app")
        shutil.rmtree(prev, ignore_errors=True)
        try:
            dest_app.rename(prev)
        except OSError as error:
            raise HTTPException(
                status_code=500,
                detail=f"Cannot update {dest_app.parent} — {error}",
            )
        try:
            copy = subprocess.run(
                ["ditto", str(src_app), str(dest_app)],
                capture_output=True, text=True, timeout=300,
            )
            if copy.returncode != 0:
                raise RuntimeError(copy.stderr.strip()[:200])
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            # Roll back to the previous bundle so the app is never left empty.
            shutil.rmtree(dest_app, ignore_errors=True)
            prev.rename(dest_app)
            raise HTTPException(status_code=500, detail=f"Copy failed: {error}")
        shutil.rmtree(prev, ignore_errors=True)
    finally:
        subprocess.run(["hdiutil", "detach", mount, "-quiet"], capture_output=True)

    new_exe = dest_app / "Contents" / "MacOS" / "UltraCrawler"

    def _restart() -> None:
        try:
            os.execv(str(new_exe), [str(new_exe), *sys.argv[1:]])
        except OSError:
            try:
                subprocess.Popen(["open", str(dest_app)])
            except OSError:
                pass

    threading.Timer(1.5, _restart).start()
    return {
        "ok": True,
        "version": release["version"],
        "installed": f"Installed {release['tag']} from the GitHub release.",
        "restarting": True,
    }


@app.post("/api/update/apply")
def update_apply() -> dict[str, Any]:
    if not REPO_IS_GIT:
        return _release_apply()
    pull = _git("pull", "--ff-only", "origin", "main")
    if pull.returncode != 0:
        pull = _git("pull", "--rebase", "origin", "main")
    if pull.returncode != 0:
        detail = (pull.stderr or pull.stdout).strip()[:300]
        raise HTTPException(status_code=500, detail=f"git pull failed: {detail}")
    uv = shutil.which("uv")
    installed = ""
    if uv:
        sync = subprocess.run(
            [uv, "sync"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            timeout=300,
        )
        installed = sync.stdout.strip()[-300:] if sync.returncode == 0 else sync.stderr.strip()[:300]
        if sync.returncode != 0:
            raise HTTPException(status_code=500, detail=f"uv sync failed: {installed}")
    version = ""  # read from the freshly pulled file; __version__ is already imported
    try:
        init_text = (REPO_ROOT / "crawler" / "__init__.py").read_text(encoding="utf-8")
        match = re.search(r'__version__ = "([^"]+)"', init_text)
        version = match.group(1) if match else ""
    except OSError:
        pass
    restart_command = list(sys.argv)

    def _restart() -> None:
        try:
            os.execv(sys.executable, restart_command)
        except OSError:
            pass

    threading.Timer(1.5, _restart).start()
    return {"ok": True, "version": version, "installed": installed, "restarting": True}


@app.get("/api/dashboard")
def dashboard() -> dict[str, Any]:
    return dashboard_payload()


@app.get("/api/state")
def current_state() -> dict[str, Any]:
    return state.snapshot()


# ---------------------------------------------------------------- license


class LicenseEmailRequest(BaseModel):
    email: str = ""


class LicenseCodeRequest(BaseModel):
    email: str = ""
    code: str = ""


class LicenseKeyRequest(BaseModel):
    key: str = ""


@app.get("/api/license")
def license_get() -> dict[str, Any]:
    from crawler import license as lic

    return lic.license_status()


@app.post("/api/license/start")
def license_start(payload: LicenseEmailRequest) -> dict[str, Any]:
    from crawler import license as lic

    try:
        lic.request_code(payload.email)
    except lic.LicenseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True}


@app.post("/api/license/finish")
def license_finish(payload: LicenseCodeRequest) -> dict[str, Any]:
    from crawler import license as lic

    try:
        status = lic.verify_code(payload.email, payload.code)
    except lic.LicenseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return status


@app.post("/api/license/activate")
def license_activate(payload: LicenseKeyRequest) -> dict[str, Any]:
    from crawler import license as lic

    try:
        status = lic.activate_key(payload.key)
    except lic.LicenseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return status


class OpenRequest(BaseModel):
    url: str

    @field_validator("url")
    @classmethod
    def public_http_url(cls, value: str) -> str:
        return CrawlRequest.public_http_url(value)


@app.post("/api/open")
def open_original(payload: OpenRequest) -> dict[str, Any]:
    webbrowser.open(payload.url, new=2)
    return {"ok": True, "url": payload.url}


@app.get("/api/page")
def page_detail(url: str) -> dict[str, Any]:
    with state.lock:
        doc = state.page_docs.get(url)
        page = next((item for item in state.pages if item.get("url") == url), None)
    if not doc and not page:
        raise HTTPException(status_code=404, detail="Page not in the current run")
    return {
        "page": page or {"url": url},
        "markdown": (doc or {}).get("markdown") or (page or {}).get("preview") or "",
    }


@app.post("/api/crawl")
def start_crawl(payload: CrawlRequest) -> dict[str, Any]:
    source = _source_for_crawl(payload)
    scope, intent = _resolved_crawl_scope(payload, source)
    with state.lock:
        if state.running:
            raise HTTPException(status_code=409, detail="A crawl is already running")
        state.running = True
        state.stop.clear()
        state.run_id = uuid.uuid4().hex[:12]
        state.phase = "start"
        state.url = payload.url
        state.source = source
        state.options = {
            "scope": scope,
            "intent": intent,
            "pause_seconds": payload.pause_seconds,
            "frequency": payload.frequency,
            "crawl_limit": payload.crawl_limit,
            "skip_crawled": payload.skip_crawled,
            "bypass": bool(payload.bypass) or bool(source.get("bypass")),
        }
        state.started_at = _now()
        state.events = []
        state.pages = []
        state.listings = []
        state.discovered = []
        state.errors = []
        state.emails = []
        state.phones = []
        state.page_docs = {}
        state.summary = {}
        source = dict(state.source)
        run_id = state.run_id
    _broadcast(
        {
            "type": "status",
            "phase": "start",
            "message": f"Starting crawl of {payload.url}",
            "scope": scope,
            "source": {
                "id": source.get("id"),
                "name": source.get("name"),
                "kind": source.get("kind"),
            },
        }
    )
    threading.Thread(target=_run_harvest, args=(payload,), daemon=True).start()
    return {"ok": True, "run_id": run_id, "source": source}


@app.post("/api/stop")
def stop_crawl() -> dict[str, Any]:
    state.stop.set()
    with state.lock:
        state.schedule_payload = None
        state.next_run = None
        running = state.running
        if running:
            state.phase = "stopping"
    _broadcast({"type": "log", "level": "warn", "message": "Stop requested"})
    if running:
        _broadcast({"type": "status", "phase": "stopping", "message": "Stopping"})
    return {"ok": True, "running": running}


@app.get("/api/export/{fmt}")
def export_results(fmt: str) -> Response:
    exporter = EXPORTERS.get(fmt)
    if exporter is None:
        raise HTTPException(status_code=404, detail="Use csv, html, or pdf")
    media_type, _filename, builder = exporter
    snapshot = state.snapshot()
    if not snapshot["listings"] and not snapshot["pages"]:
        raise HTTPException(status_code=404, detail="No crawl results to export yet")
    payload = builder(snapshot)
    filename = export_filename(snapshot, fmt)
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _event_stream() -> AsyncIterator[str]:
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=256)
    with state.lock:
        state.subscribers.append(queue)
    try:
        yield f"data: {json.dumps({'type': 'hello', 'state': state.snapshot()}, default=str)}\n\n"
        while True:
            event = await queue.get()
            if event is None:
                break
            yield f"data: {json.dumps(event, default=str)}\n\n"
    finally:
        with state.lock:
            if queue in state.subscribers:
                state.subscribers.remove(queue)


@app.get("/api/events")
async def events() -> StreamingResponse:
    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.get("/")
def index() -> FileResponse:
    # The webview window has no built-in Cmd+R; a stale cached index.html
    # would keep old app.js/styles forever. Never cache the shell itself.
    return FileResponse(UI_DIR / "index.html", headers={"Cache-Control": "no-store"})


def _public_host(value: str) -> str:
    raw = (value or "").strip().lower()
    if not raw:
        raise HTTPException(400, "Enter a public host")
    if "://" in raw:
        host = urlparse(raw).hostname or ""
    else:
        host = raw.split("/")[0].split(":")[0]
    host = host.removeprefix("www.")
    try:
        public_url(f"https://{host}")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and not ip.is_global:
        raise HTTPException(400, "Enter a public host")
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise HTTPException(404, "Could not resolve host") from exc
    for info in infos:
        resolved = ipaddress.ip_address(info[4][0])
        if not resolved.is_global:
            raise HTTPException(400, "Enter a public host")
    return host


def _looks_like_image(data: bytes, content_type: str) -> bool:
    if "image" in content_type:
        return True
    return data.startswith((b"\x00\x00\x01\x00", b"\x89PNG", b"GIF8", b"\xff\xd8", b"RIFF"))


async def _fetch_public_image(client: httpx.AsyncClient, url: str) -> tuple[bytes, str] | None:
    current = url
    for _ in range(4):
        parsed = urlparse(current)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        try:
            _public_host(parsed.hostname)
        except HTTPException:
            return None
        try:
            response = await client.get(current)
        except httpx.HTTPError:
            return None
        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("location")
            if not location:
                return None
            current = urljoin(current, location)
            continue
        if response.status_code >= 400:
            return None
        data = response.content
        if not data or len(data) > MAX_FAVICON_BYTES:
            return None
        content_type = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
        if not _looks_like_image(data, content_type):
            return None
        media = content_type if content_type.startswith("image/") else "image/x-icon"
        return data, media
    return None


async def _fetch_public_html(client: httpx.AsyncClient, url: str) -> tuple[str, str] | None:
    current = url
    for _ in range(4):
        parsed = urlparse(current)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        try:
            _public_host(parsed.hostname)
        except HTTPException:
            return None
        try:
            response = await client.get(current)
        except httpx.HTTPError:
            return None
        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("location")
            if not location:
                return None
            current = urljoin(current, location)
            continue
        if response.status_code >= 400:
            return None
        data = response.content[: MAX_HTML_BYTES + 1]
        if not data or len(data) > MAX_HTML_BYTES:
            data = data[:MAX_HTML_BYTES]
        content_type = (response.headers.get("content-type") or "").lower()
        if "html" not in content_type and not data.lstrip().startswith((b"<!DOCTYPE", b"<html", b"<HTML")):
            return None
        return data.decode("utf-8", "ignore"), str(response.url)
    return None


def _icon_urls_from_html(html: str, base: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for tag in ICON_LINK.findall(html):
        if not ICON_REL.search(tag):
            continue
        match = ICON_HREF.search(tag)
        if not match:
            continue
        href = urljoin(base, match.group(1).strip())
        if href in seen:
            continue
        seen.add(href)
        urls.append(href)
    return urls


async def _site_favicon(host: str) -> tuple[bytes, str]:
    cached = FAVICON_CACHE.get(host)
    now = time.time()
    if cached and now - cached[2] < FAVICON_TTL:
        return cached[0], cached[1]
    urls = [
        f"https://{host}/favicon.ico",
        f"https://www.{host}/favicon.ico",
        f"https://{host}/apple-touch-icon.png",
    ]
    headers = {"User-Agent": f"Ultra-Web-Crawler/{__version__}"}
    async with httpx.AsyncClient(timeout=5.0, follow_redirects=False, headers=headers) as client:
        for url in urls:
            found = await _fetch_public_image(client, url)
            if found:
                FAVICON_CACHE[host] = (found[0], found[1], now)
                return found
        for page in (f"https://{host}/", f"https://www.{host}/"):
            html = await _fetch_public_html(client, page)
            if not html:
                continue
            for icon_url in _icon_urls_from_html(html[0], html[1]):
                found = await _fetch_public_image(client, icon_url)
                if found:
                    FAVICON_CACHE[host] = (found[0], found[1], now)
                    return found
    raise HTTPException(404, "No favicon")


@app.get("/api/favicon")
async def site_favicon(host: str = Query(..., min_length=1, max_length=253)) -> Response:
    data, media = await _site_favicon(_public_host(host))
    return Response(content=data, media_type=media, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/favicon.ico")
def favicon() -> FileResponse:
    ico = UI_DIR / "favicon.ico"
    if ico.exists():
        return FileResponse(ico, media_type="image/x-icon")
    return FileResponse(UI_DIR / "favicon.png", media_type="image/png")


app.mount("/ui", StaticFiles(directory=UI_DIR), name="ui")
