"""Local HTTP API for Ultra - Web Crawler."""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from crawler.client import api_url, make_client
from crawler.export import EXPORTERS
from crawler.listings import harvest_source, resolve_source
from crawler.sites import catalog_config, create_site, delete_site, get_site, list_sites, update_site
from crawler.store import new_run_dir, runs_dir, write_json

FREQUENCY_HOURS = {
    "once": 0,
    "hourly": 1,
    "6h": 6,
    "daily": 24,
}


def _config() -> dict[str, Any]:
    return catalog_config()

UI_DIR = Path(__file__).resolve().parent / "desktop_ui"


class CrawlRequest(BaseModel):
    url: str
    crawl_limit: int = Field(default=8, ge=0, le=40)
    map_limit: int = Field(default=40, ge=1, le=200)
    scope: str = Field(default="listings")
    intent: str = Field(default="", max_length=200)
    pause_seconds: float = Field(default=1, ge=0, le=30)
    frequency: str = Field(default="once")

    @field_validator("scope")
    @classmethod
    def known_scope(cls, value: str) -> str:
        scope = value.strip().lower()
        if scope not in {"site", "products", "listings", "other"}:
            raise ValueError("Scope must be site, products, listings, or other")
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


class SiteRequest(BaseModel):
    name: str
    kind: str = "custom"
    url: str
    crawl_url: str = ""
    listing_patterns: list[str] | str = Field(default_factory=list)
    include_paths: list[str] | str = Field(default_factory=list)
    exclude_paths: list[str] | str = Field(default_factory=list)
    scope: str = "listings"
    intent: str = Field(default="", max_length=200)
    pause_seconds: float = Field(default=1, ge=0, le=30)
    frequency: str = "once"
    crawl_limit: int = Field(default=8, ge=1, le=40)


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
        self.errors: list[dict[str, str]] = []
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
                },
            }


state = RunState()
app = FastAPI(title="Ultra - Web Crawler", docs_url=None, redoc_url=None)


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
            elif listing.get("title") and not existing.get("title"):
                existing["title"] = listing["title"]
        elif kind == "discovered":
            href = str(event.get("url") or "")
            if href and href not in state.discovered:
                state.discovered.append(href)
        elif kind == "error":
            state.errors.append(
                {
                    "stage": str(event.get("stage") or "run"),
                    "message": str(event.get("message") or "unknown error"),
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
            }
    _broadcast(event)


def _run_harvest(payload: CrawlRequest) -> None:
    config = _config()
    defaults = config.get("defaults") or {}
    source = resolve_source(payload.url, config)
    timeout_ms = int(defaults.get("timeout_ms", 60000))
    client = make_client(timeout=max(120.0, timeout_ms / 1000 + 30))
    try:
        result = harvest_source(
            client,
            source,
            defaults,
            timeout_ms,
            payload.crawl_limit,
            payload.map_limit,
            on_event=_handle_event,
            should_stop=state.stop.is_set,
            options={
                "scope": payload.scope,
                "intent": payload.intent,
                "pause_seconds": payload.pause_seconds,
            },
        )
        page_docs = result.pop("_page_docs", {})
        with state.lock:
            state.page_docs = page_docs
        try:
            run_dir = new_run_dir()
            write_json(
                run_dir / f"{source['id']}.desktop.json",
                {key: value for key, value in result.items() if not key.startswith("_")},
            )
        except OSError:
            pass
    except Exception as exc:  # noqa: BLE001
        _handle_event({"type": "error", "stage": "run", "message": str(exc)})
        _handle_event(
            {
                "type": "done",
                "ok": False,
                "listing_count": 0,
                "page_count": 0,
                "error_count": 1,
                "stopped": state.stop.is_set(),
            }
        )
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


@app.on_event("startup")
async def _remember_loop() -> None:
    state.loop = asyncio.get_running_loop()
    threading.Thread(target=_scheduler_loop, daemon=True).start()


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
    return {"ok": engine["ok"], "engine": engine, "run": snap}


@app.get("/api/sources")
def sources() -> dict[str, Any]:
    return {"sources": list_sites()}


@app.get("/api/sources/{site_id}")
def read_source(site_id: str) -> dict[str, Any]:
    site = get_site(site_id)
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    return site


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
    return {
        "sites": len(sites),
        "pages": pages,
        "info": info,
        "chars": chars,
        "runs": runs,
    }


@app.get("/api/dashboard")
def dashboard() -> dict[str, Any]:
    return dashboard_payload()


@app.get("/api/state")
def current_state() -> dict[str, Any]:
    return state.snapshot()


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
    with state.lock:
        if state.running:
            raise HTTPException(status_code=409, detail="A crawl is already running")
        state.running = True
        state.stop.clear()
        state.run_id = uuid.uuid4().hex[:12]
        state.phase = "start"
        state.url = payload.url
        state.source = resolve_source(payload.url, _config())
        state.options = {
            "scope": payload.scope,
            "intent": payload.intent,
            "pause_seconds": payload.pause_seconds,
            "frequency": payload.frequency,
            "crawl_limit": payload.crawl_limit,
        }
        state.started_at = _now()
        state.events = []
        state.pages = []
        state.listings = []
        state.discovered = []
        state.errors = []
        state.page_docs = {}
        state.summary = {}
        source = dict(state.source)
        run_id = state.run_id
    _broadcast(
        {
            "type": "status",
            "phase": "start",
            "message": f"Starting crawl of {payload.url}",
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
    _broadcast({"type": "log", "level": "warn", "message": "Stop requested"})
    return {"ok": True}


@app.get("/api/export/{fmt}")
def export_results(fmt: str) -> Response:
    exporter = EXPORTERS.get(fmt)
    if exporter is None:
        raise HTTPException(status_code=404, detail="Use csv, html, or pdf")
    media_type, filename, builder = exporter
    snapshot = state.snapshot()
    if not snapshot["listings"] and not snapshot["pages"]:
        raise HTTPException(status_code=404, detail="No crawl results to export yet")
    payload = builder(snapshot)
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
    return FileResponse(UI_DIR / "index.html")


app.mount("/ui", StaticFiles(directory=UI_DIR), name="ui")
