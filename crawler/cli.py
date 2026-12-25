"""CLI for scrape, map, crawl, smoke, and multi-source scan tests."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

import httpx
import yaml

from crawler.client import api_url, make_client
from crawler.store import new_run_dir, write_json

SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")


def project_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "config" / "sources.yaml").exists():
        return cwd
    return Path(__file__).resolve().parent.parent


BUNDLED_SOURCES = Path(__file__).resolve().parent / "config" / "sources.yaml"


def _default_sources_path() -> Path:
    root_config = project_root() / "config" / "sources.yaml"
    if root_config.exists():
        return root_config
    return BUNDLED_SOURCES


DEFAULT_SOURCES = _default_sources_path()


def _doc_to_dict(doc: Any) -> dict[str, Any]:
    if doc is None:
        return {}
    if isinstance(doc, dict):
        return doc
    if hasattr(doc, "model_dump"):
        return doc.model_dump()
    payload: dict[str, Any] = {}
    for key in ("markdown", "html", "links", "metadata", "warning"):
        if hasattr(doc, key):
            payload[key] = getattr(doc, key)
    return payload


def _metadata(doc: dict[str, Any]) -> dict[str, Any]:
    meta = doc.get("metadata") or {}
    if hasattr(meta, "model_dump"):
        return meta.model_dump()
    return meta if isinstance(meta, dict) else {}


def cmd_health(_: argparse.Namespace) -> int:
    candidates = (f"{api_url()}/health/readiness", f"{api_url()}/health")
    last_error = "no health endpoint responded"
    for url in candidates:
        try:
            response = httpx.get(url, timeout=5.0)
            response.raise_for_status()
            payload = response.json() if response.content else {}
            if isinstance(payload, dict) and payload.get("status") not in (None, "ok"):
                last_error = f"{url}: unexpected status {payload.get('status')!r}"
                continue
            print(response.text.strip() or f"ok {url}")
            return 0
        except (httpx.HTTPError, ValueError) as exc:
            last_error = f"{url}: {exc}"
    print(f"Firecrawl is not ready: {last_error}", file=sys.stderr)
    return 1


def cmd_scrape(args: argparse.Namespace) -> int:
    client = make_client()
    doc = _doc_to_dict(
        client.scrape(args.url, formats=["markdown", "links"], timeout=args.timeout)
    )
    meta = _metadata(doc)
    markdown = doc.get("markdown") or ""
    print(f"url: {args.url}")
    print(f"status: {meta.get('status_code') or meta.get('statusCode')}")
    print(f"title: {meta.get('title')}")
    print(f"markdown_chars: {len(markdown)}")
    print(f"links: {len(doc.get('links') or [])}")
    if args.out:
        write_json(Path(args.out), doc)
        print(f"wrote: {args.out}")
    elif args.preview:
        print("---")
        print(markdown[: args.preview])
    status = meta.get("status_code") or meta.get("statusCode")
    if isinstance(status, int) and not (200 <= status < 300 or status == 204):
        return 1
    return 0 if markdown else 1


def cmd_map(args: argparse.Namespace) -> int:
    client = make_client()
    result = client.map(url=args.url, limit=args.limit)
    links = getattr(result, "links", None)
    if links is None and isinstance(result, dict):
        links = result.get("links") or result.get("urls") or []
    urls: list[str] = []
    for item in links or []:
        if isinstance(item, str):
            urls.append(item)
        elif isinstance(item, dict):
            urls.append(item.get("url") or item.get("href") or "")
        else:
            urls.append(getattr(item, "url", "") or str(item))
    urls = [u for u in urls if u]
    print(f"url: {args.url}")
    print(f"discovered: {len(urls)}")
    for item in urls[: args.limit]:
        print(item)
    if args.out:
        write_json(Path(args.out), {"url": args.url, "links": urls})
        print(f"wrote: {args.out}")
    return 0 if urls else 1


def cmd_crawl(args: argparse.Namespace) -> int:
    client = make_client()
    job = client.crawl(
        url=args.url,
        limit=args.limit,
        scrape_options={"formats": ["markdown", "links"]},
        poll_interval=2,
        timeout=args.timeout,
    )
    data = getattr(job, "data", None) or []
    docs = [_doc_to_dict(item) for item in data]
    print(f"url: {args.url}")
    print(f"status: {getattr(job, 'status', None)}")
    print(f"pages: {len(docs)}")
    for doc in docs:
        meta = _metadata(doc)
        source = meta.get("source_url") or meta.get("sourceURL") or meta.get("url")
        print(f"- {source} ({len(doc.get('markdown') or '')} chars)")
    if args.out:
        write_json(
            Path(args.out),
            {"url": args.url, "status": getattr(job, "status", None), "data": docs},
        )
        print(f"wrote: {args.out}")
    status = getattr(job, "status", None)
    return 0 if docs and status == "completed" else 1


def _load_sources(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return payload


def cmd_smoke(args: argparse.Namespace) -> int:
    health = cmd_health(args)
    if health != 0:
        return health
    scrape_args = argparse.Namespace(
        url="https://example.com",
        timeout=60000,
        out=None,
        preview=400,
    )
    return cmd_scrape(scrape_args)


def cmd_scan(args: argparse.Namespace) -> int:
    health = cmd_health(args)
    if health != 0:
        return health

    config = _load_sources(Path(args.config))
    defaults = config.get("defaults") or {}
    timeout_ms = int(defaults.get("timeout_ms", 60000))
    map_limit = int(defaults.get("map_limit", 15))
    run_dir = new_run_dir()
    summary: list[dict[str, Any]] = []
    client = make_client(timeout=max(90.0, timeout_ms / 1000 + 15))

    for source in config.get("sources") or []:
        if not isinstance(source, dict) or not source.get("id") or not source.get("url"):
            summary.append(
                {
                    "id": source.get("id") if isinstance(source, dict) else None,
                    "ok": False,
                    "errors": ["source is missing id or url"],
                }
            )
            print("\n[invalid] source is missing id or url")
            continue
        source_id = str(source["id"])
        if not SAFE_ID.match(source_id):
            summary.append(
                {
                    "id": source_id,
                    "ok": False,
                    "errors": ["source id must be a simple slug"],
                }
            )
            print(f"\n[{source_id}] invalid source id")
            continue
        entry: dict[str, Any] = {
            "id": source_id,
            "kind": source.get("kind"),
            "url": source["url"],
            "ok": True,
            "errors": [],
        }
        tests = source.get("tests") or ["scrape"]
        print(f"\n[{source_id}] {source['url']}")

        if "scrape" in tests:
            try:
                doc = _doc_to_dict(
                    client.scrape(
                        source["url"],
                        formats=defaults.get("scrape_formats") or ["markdown", "links"],
                        timeout=timeout_ms,
                    )
                )
                meta = _metadata(doc)
                markdown = doc.get("markdown") or ""
                scrape_info = {
                    "status_code": meta.get("status_code") or meta.get("statusCode"),
                    "title": meta.get("title"),
                    "markdown_chars": len(markdown),
                    "links": len(doc.get("links") or []),
                    "preview": markdown[:500],
                }
                entry["scrape"] = scrape_info
                write_json(run_dir / f"{source_id}.scrape.json", doc)
                print(
                    f"  scrape: status={scrape_info['status_code']} "
                    f"title={scrape_info['title']!r} chars={scrape_info['markdown_chars']}"
                )
                status = scrape_info["status_code"]
                if not markdown:
                    entry["ok"] = False
                    entry["errors"].append("empty markdown")
                elif isinstance(status, int) and not (200 <= status < 400):
                    entry["ok"] = False
                    entry["errors"].append(f"http {status}")
            except Exception as exc:
                entry["ok"] = False
                entry["errors"].append(f"scrape: {exc}")
                print(f"  scrape failed: {exc}")

        if "map" in tests:
            try:
                result = client.map(url=source["url"], limit=map_limit)
                links = getattr(result, "links", None)
                if links is None and isinstance(result, dict):
                    links = result.get("links") or []
                urls = []
                for item in links or []:
                    if isinstance(item, str):
                        urls.append(item)
                    elif isinstance(item, dict):
                        urls.append(item.get("url") or "")
                    else:
                        urls.append(getattr(item, "url", "") or "")
                urls = [u for u in urls if u]
                entry["map"] = {"discovered": len(urls), "sample": urls[:10]}
                write_json(run_dir / f"{source_id}.map.json", {"links": urls})
                print(f"  map: discovered={len(urls)}")
                if not urls:
                    entry["ok"] = False
                    entry["errors"].append("map discovered 0 urls")
            except Exception as exc:
                entry["ok"] = False
                entry["errors"].append(f"map: {exc}")
                print(f"  map failed: {exc}")

        summary.append(entry)

    write_json(run_dir / "summary.json", summary)
    ok_count = sum(1 for item in summary if item["ok"])
    print(f"\nscan complete: {ok_count}/{len(summary)} sources ok")
    print(f"wrote: {run_dir}")
    return 0 if ok_count == len(summary) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ultra - Web Crawler")
    parser.add_argument("--debug", action="store_true", help="Show traceback on unexpected errors")
    sub = parser.add_subparsers(dest="command", required=True)

    health = sub.add_parser("health", help="Check local Firecrawl readiness")
    health.set_defaults(func=cmd_health)

    smoke = sub.add_parser("smoke", help="Health check plus scrape example.com")
    smoke.set_defaults(func=cmd_smoke)

    scrape = sub.add_parser("scrape", help="Scrape one URL")
    scrape.add_argument("url")
    scrape.add_argument("--timeout", type=int, default=60000, help="Scrape timeout in milliseconds")
    scrape.add_argument("--out")
    scrape.add_argument("--preview", type=int, default=0)
    scrape.set_defaults(func=cmd_scrape)

    mapped = sub.add_parser("map", help="Discover URLs on a site")
    mapped.add_argument("url")
    mapped.add_argument("--limit", type=int, default=15)
    mapped.add_argument("--out")
    mapped.set_defaults(func=cmd_map)

    crawl = sub.add_parser("crawl", help="Crawl a site with a small page limit")
    crawl.add_argument("url")
    crawl.add_argument("--limit", type=int, default=3)
    crawl.add_argument("--timeout", type=int, default=120, help="Crawl wait timeout in seconds")
    crawl.add_argument("--out")
    crawl.set_defaults(func=cmd_crawl)

    scan = sub.add_parser("scan", help="Run the seed-source test scan")
    scan.add_argument("--config", default=str(DEFAULT_SOURCES))
    scan.set_defaults(func=cmd_scan)

    from crawler.compare import add_compare_parser
    from crawler.desktop import add_desktop_parser
    from crawler.listings import add_listings_parser

    add_compare_parser(sub)
    add_listings_parser(sub)
    add_desktop_parser(sub)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        if args.debug:
            raise
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
