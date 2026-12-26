"""Write scan results to data/runs as JSON."""

from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        # Bundled .app: keep data outside the bundle so it survives updates.
        root = Path.home() / "Library" / "Application Support" / "Ultra Web Crawler"
        root.mkdir(parents=True, exist_ok=True)
        return root
    cwd = Path.cwd()
    if (cwd / "config" / "sources.yaml").exists():
        return cwd
    return Path(__file__).resolve().parent.parent


def runs_dir() -> Path:
    return project_root() / "data" / "runs"


def new_run_dir() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path = runs_dir() / stamp
    path.mkdir(parents=True, exist_ok=False)
    return path


_CRAWLED_LOCK = threading.Lock()


@contextmanager
def _crawled_guard() -> Iterator[None]:
    path = crawled_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name("crawled.lock")
    with _CRAWLED_LOCK:
        with open(lock_path, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def crawled_path() -> Path:
    return project_root() / "data" / "crawled.json"


def crawled_key(url: str) -> str:
    raw = str(url or "").strip().split("#", 1)[0]
    if not raw:
        return ""
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if not host:
        return raw.rstrip("/")
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{host}{path}{query}"


def _read_crawled_urls() -> set[str] | None:
    path = crawled_path()
    if not path.exists():
        return set()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    raw = payload.get("urls") if isinstance(payload, dict) else payload
    if not isinstance(raw, list):
        return None
    return {crawled_key(item) for item in raw if crawled_key(str(item))}


def load_crawled_urls() -> set[str]:
    with _crawled_guard():
        urls = _read_crawled_urls()
    return urls or set()


def remember_crawled_url(url: str) -> None:
    remember_crawled_urls([url])


def remember_crawled_urls(urls: Any) -> None:
    """Persist several crawled URLs in one lock + write.

    The per-page version rewrote the whole sorted JSON file on every page;
    batching keeps a 40-page crawl to a handful of writes.
    """
    keys = {crawled_key(str(url)) for url in urls or []}
    keys.discard("")
    if not keys:
        return
    with _crawled_guard():
        existing = _read_crawled_urls()
        if existing is None:
            return
        if keys <= existing:
            return
        existing |= keys
        write_json(crawled_path(), {"urls": sorted(existing)})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, default=str)
            handle.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
