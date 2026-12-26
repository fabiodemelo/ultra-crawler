"""SQLite index over data/runs for fast cross-run listing search.

The run JSON files stay the source of truth. This module derives a
queryable index (listings + runs tables) so the app can search every
listing ever found, dedupe by site + listing id, and track which rows
have been pushed to the website database via API.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from crawler.store import project_root, runs_dir

_LOCK = threading.Lock()

_LISTING_FIELDS = (
    "listing_id",
    "title",
    "url",
    "kind",
    "image",
    "form",
    "phone",
    "name",
    "email",
    "description",
    "price",
    "location",
    "beds",
    "baths",
    "sqft",
    "status",
    "date",
    "case_number",
)

_KNOWN_KEYS = set(_LISTING_FIELDS) | {"id", "extra"}


def index_path() -> Path:
    return project_root() / "data" / "index.sqlite3"


def connect() -> sqlite3.Connection:
    path = index_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    ensure_schema(conn)
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS runs (
            run_dir   TEXT NOT NULL,
            file      TEXT NOT NULL DEFAULT '',
            site      TEXT,
            ts        TEXT,
            name      TEXT,
            ok        INTEGER,
            listing_count INTEGER DEFAULT 0,
            page_count    INTEGER DEFAULT 0,
            error_count   INTEGER DEFAULT 0,
            blocked   INTEGER DEFAULT 0,
            site_unreachable INTEGER DEFAULT 0,
            PRIMARY KEY (run_dir, file)
        );
        CREATE TABLE IF NOT EXISTS listings (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            site        TEXT NOT NULL,
            listing_id  TEXT NOT NULL,
            title       TEXT,
            url         TEXT,
            kind        TEXT,
            image       TEXT,
            form        TEXT,
            phone       TEXT,
            name        TEXT,
            email       TEXT,
            description TEXT,
            price       TEXT,
            location    TEXT,
            beds        TEXT,
            baths       TEXT,
            sqft        TEXT,
            status      TEXT,
            date        TEXT,
            case_number TEXT,
            extra       TEXT,
            run_dir     TEXT,
            first_seen  TEXT,
            last_seen   TEXT,
            synced      INTEGER DEFAULT 0,
            UNIQUE(site, listing_id)
        );
        CREATE INDEX IF NOT EXISTS idx_listings_site ON listings(site);
        CREATE INDEX IF NOT EXISTS idx_listings_kind ON listings(kind);
        CREATE INDEX IF NOT EXISTS idx_listings_last_seen ON listings(last_seen DESC);
        """
    )
    conn.commit()


def _ts_from_dir(run_dir_name: str) -> str:
    # Run folders are named like 20261224T194034038397Z; fall back to now.
    try:
        stamp = datetime.strptime(run_dir_name, "%Y%m%dT%H%M%S%fZ")
        return stamp.replace(tzinfo=UTC).isoformat()
    except ValueError:
        return datetime.now(UTC).isoformat()


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def index_run_payload(run_dir_name: str, payload: dict[str, Any], file: str = "") -> int:
    """Index one run JSON payload. Returns the number of listings upserted."""
    if not isinstance(payload, dict):
        return 0
    site = _clean(payload.get("id") or payload.get("source")) or ""
    if not site:
        return 0
    ts = _ts_from_dir(run_dir_name)
    ok = 1 if payload.get("ok") else 0
    blocked = 1 if payload.get("blocked") else 0
    unreachable = 1 if payload.get("site_unreachable") else 0
    errors = payload.get("errors") or []
    error_count = len(errors) if isinstance(errors, list) else 0

    with _LOCK:
        conn = connect()
        try:
            conn.execute(
                """
                INSERT INTO runs (run_dir, file, site, ts, name, ok, listing_count,
                                  page_count, error_count, blocked, site_unreachable)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_dir, file) DO UPDATE SET
                    site=excluded.site, ts=excluded.ts,
                    name=excluded.name, ok=excluded.ok,
                    listing_count=excluded.listing_count, page_count=excluded.page_count,
                    error_count=excluded.error_count, blocked=excluded.blocked,
                    site_unreachable=excluded.site_unreachable
                """,
                (
                    run_dir_name,
                    file,
                    site,
                    ts,
                    _clean(payload.get("name")),
                    ok,
                    int(payload.get("listing_count") or 0),
                    int(payload.get("page_count") or 0),
                    error_count,
                    blocked,
                    unreachable,
                ),
            )
            count = 0
            for item in payload.get("listings") or []:
                if not isinstance(item, dict):
                    continue
                listing_id = _clean(item.get("id")) or _clean(item.get("url")) or _clean(item.get("title"))
                if not listing_id:
                    continue
                extra = {k: v for k, v in item.items() if k not in _KNOWN_KEYS}
                values = {field: _clean(item.get(field)) for field in _LISTING_FIELDS}
                # Never degrade a field: a re-crawl that extracts fewer
                # details must not erase a better earlier record.
                keep = (
                    ", ".join(
                        f"{field}=COALESCE(NULLIF(excluded.{field}, ''), listings.{field})"
                        for field in _LISTING_FIELDS[1:]
                    )
                )
                conn.execute(
                    f"""
                    INSERT INTO listings
                        (site, listing_id, title, url, kind, image, form, phone, name,
                         email, description, price, location, beds, baths, sqft, status,
                         date, case_number, extra, run_dir, first_seen, last_seen)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(site, listing_id) DO UPDATE SET
                        {keep},
                        extra=COALESCE(excluded.extra, listings.extra),
                        run_dir=excluded.run_dir, last_seen=excluded.last_seen
                    """, 
                    (site, listing_id, *(values[f] for f in _LISTING_FIELDS[1:]),
                     json.dumps(extra) if extra else None, run_dir_name, ts, ts),
                )
                count += 1
            conn.commit()
            return count
        finally:
            conn.close()


def index_run_dir(run_dir: Path) -> int:
    """Index every JSON payload in a run folder. Returns listings upserted."""
    total = 0
    name = Path(run_dir).name
    for path in sorted(Path(run_dir).glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            total += index_run_payload(name, payload, path.name)
    return total


def sync_loop() -> None:
    """Keep the index current while the app runs (not just at startup)."""
    import time as _time

    while True:
        try:
            sync_new_runs()
        except Exception:  # noqa: BLE001
            pass
        _time.sleep(60)


def sync_new_runs() -> int:
    """Index any run folders not present in the runs table. Returns folders indexed."""
    conn = connect()
    try:
        indexed = {
            row[0]
            for row in conn.execute("SELECT DISTINCT run_dir FROM runs")
        }
    finally:
        conn.close()
    root = runs_dir()
    if not root.is_dir():
        return 0
    fresh = 0
    for path in sorted(root.iterdir()):
        if not path.is_dir() or path.name in indexed:
            continue
        if index_run_dir(path):
            fresh += 1
        else:
            # Record empty folders too so we do not rescan them every startup.
            conn = connect()
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO runs (run_dir, file, site, ts, ok, listing_count, page_count, error_count, blocked, site_unreachable)"
                    " VALUES (?, '', '', ?, 0, 0, 0, 0, 0, 0)",
                    (path.name, _ts_from_dir(path.name)),
                )
                conn.commit()
            finally:
                conn.close()
            fresh += 1
    return fresh


def query_listings(
    q: str = "",
    site: str = "",
    kind: str = "",
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if q:
        clauses.append(
            "(title LIKE ? OR listing_id LIKE ? OR description LIKE ? OR url LIKE ? OR location LIKE ? OR case_number LIKE ?)"
        )
        like = f"%{q}%"
        params.extend([like] * 6)
    if site:
        clauses.append("site = ?")
        params.append(site)
    if kind:
        clauses.append("kind = ?")
        params.append(kind)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    limit = max(1, min(int(limit or 100), 500))
    offset = max(0, int(offset or 0))
    conn = connect()
    try:
        total = conn.execute(f"SELECT COUNT(*) FROM listings{where}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM listings{where} ORDER BY last_seen DESC, id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            if item.get("extra"):
                try:
                    item["extra"] = json.loads(item["extra"])
                except json.JSONDecodeError:
                    item["extra"] = None
            items.append(item)
        return {"total": total, "limit": limit, "offset": offset, "items": items}
    finally:
        conn.close()


def mark_synced(ids: list[int]) -> int:
    if not ids:
        return 0
    conn = connect()
    try:
        conn.executemany("UPDATE listings SET synced = 1 WHERE id = ?", [(i,) for i in ids])
        conn.commit()
        return len(ids)
    finally:
        conn.close()


def stats() -> dict[str, Any]:
    conn = connect()
    try:
        listings = conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
        runs = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        sites = conn.execute("SELECT COUNT(DISTINCT site) FROM listings").fetchone()[0]
        unsynced = conn.execute("SELECT COUNT(*) FROM listings WHERE synced = 0").fetchone()[0]
        return {"listings": listings, "runs": runs, "sites": sites, "unsynced": unsynced}
    finally:
        conn.close()