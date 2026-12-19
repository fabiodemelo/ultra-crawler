"""Benchmark seed URLs across Firecrawl, Crawl4AI, and Crawlee."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable

import yaml

from crawler.cli import DEFAULT_SOURCES, _doc_to_dict, _metadata, project_root
from crawler.client import make_client
from crawler.store import new_run_dir, write_json


def _crawl4ai_base_dir() -> Path:
    path = project_root() / "data" / ".crawl4ai"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _ensure_compare_env() -> None:
    os.environ.setdefault("CRAWL4_AI_BASE_DIRECTORY", str(_crawl4ai_base_dir()))
    os.environ.setdefault("CRAWL4AI_NO_CLOUD_NOTICE", "1")
    crawlee_home = project_root() / "data" / ".crawlee"
    crawlee_home.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("CRAWLEE_STORAGE_DIR", str(crawlee_home))


@dataclass
class ScrapeMetrics:
    engine: str
    source_id: str
    url: str
    ok: bool
    elapsed_ms: float
    status_code: int | None = None
    title: str | None = None
    content_chars: int = 0
    links: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _load_sources(path: Path) -> dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return payload


def _link_count_crawl4ai(links: Any) -> int:
    if not isinstance(links, dict):
        return 0
    total = 0
    for bucket in ("internal", "external"):
        items = links.get(bucket) or []
        if isinstance(items, list):
            total += len(items)
    return total


async def scrape_firecrawl(source_id: str, url: str, timeout_ms: int) -> ScrapeMetrics:
    started = time.perf_counter()
    try:
        client = make_client(timeout=max(90.0, timeout_ms / 1000 + 15))
        doc = _doc_to_dict(
            client.scrape(url, formats=["markdown", "links"], timeout=timeout_ms)
        )
        meta = _metadata(doc)
        markdown = doc.get("markdown") or ""
        status = meta.get("status_code") or meta.get("statusCode")
        if isinstance(status, str) and status.isdigit():
            status = int(status)
        ok = bool(markdown) and (
            not isinstance(status, int) or (200 <= status < 400 or status == 204)
        )
        return ScrapeMetrics(
            engine="firecrawl",
            source_id=source_id,
            url=url,
            ok=ok,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            status_code=status if isinstance(status, int) else None,
            title=meta.get("title"),
            content_chars=len(markdown),
            links=len(doc.get("links") or []),
        )
    except Exception as exc:  # noqa: BLE001
        return ScrapeMetrics(
            engine="firecrawl",
            source_id=source_id,
            url=url,
            ok=False,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            error=str(exc),
        )


async def scrape_crawl4ai(source_id: str, url: str, timeout_ms: int) -> ScrapeMetrics:
    _ensure_compare_env()
    from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

    started = time.perf_counter()
    try:
        browser_config = BrowserConfig(headless=True, verbose=False)
        run_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            page_timeout=timeout_ms,
        )
        async with AsyncWebCrawler(
            config=browser_config,
            base_directory=str(_crawl4ai_base_dir()),
        ) as crawler:
            result = await crawler.arun(url=url, config=run_config)
        markdown = str(getattr(result, "markdown", None) or "")
        meta = result.metadata if isinstance(result.metadata, dict) else {}
        status = result.status_code
        ok = bool(result.success) and bool(markdown)
        return ScrapeMetrics(
            engine="crawl4ai",
            source_id=source_id,
            url=url,
            ok=ok,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            status_code=status,
            title=meta.get("title"),
            content_chars=len(markdown),
            links=_link_count_crawl4ai(result.links),
            error=result.error_message,
        )
    except Exception as exc:  # noqa: BLE001
        return ScrapeMetrics(
            engine="crawl4ai",
            source_id=source_id,
            url=url,
            ok=False,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            error=str(exc),
        )


async def scrape_crawlee(source_id: str, url: str, timeout_ms: int) -> ScrapeMetrics:
    _ensure_compare_env()
    from crawlee.crawlers import PlaywrightCrawler, PlaywrightCrawlingContext

    started = time.perf_counter()
    captured: dict[str, Any] = {}

    async def handler(context: PlaywrightCrawlingContext) -> None:
        page = context.page
        title = await page.title()
        body_text = await page.inner_text("body")
        hrefs = await page.eval_on_selector_all(
            "a[href]", "elements => elements.map(el => el.href)"
        )
        status = context.response.status if context.response else None
        captured.update(
            {
                "title": title,
                "content_chars": len(body_text or ""),
                "links": len({h for h in hrefs or [] if h}),
                "status_code": status,
            }
        )

    try:
        nav = timedelta(milliseconds=timeout_ms)
        crawler = PlaywrightCrawler(
            max_requests_per_crawl=1,
            navigation_timeout=nav,
            request_handler_timeout=nav + timedelta(seconds=30),
            headless=True,
        )
        crawler.router.default_handler(handler)
        await crawler.run([url])
        content_chars = int(captured.get("content_chars") or 0)
        ok = content_chars > 0
        return ScrapeMetrics(
            engine="crawlee",
            source_id=source_id,
            url=url,
            ok=ok,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            status_code=captured.get("status_code"),
            title=captured.get("title"),
            content_chars=content_chars,
            links=int(captured.get("links") or 0),
        )
    except Exception as exc:  # noqa: BLE001
        return ScrapeMetrics(
            engine="crawlee",
            source_id=source_id,
            url=url,
            ok=False,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            error=str(exc),
        )


ENGINE_HANDLERS: dict[str, Callable[[str, str, int], Awaitable[ScrapeMetrics]]] = {
    "firecrawl": scrape_firecrawl,
    "crawl4ai": scrape_crawl4ai,
    "crawlee": scrape_crawlee,
}


def _print_table(rows: list[ScrapeMetrics]) -> None:
    print(
        f"{'engine':<10} {'source':<18} {'ok':<5} {'ms':>8} {'status':>6} "
        f"{'chars':>8} {'links':>6}  title"
    )
    print("-" * 95)
    for row in rows:
        title = (row.title or "")[:40].replace("\n", " ")
        print(
            f"{row.engine:<10} {row.source_id:<18} {str(row.ok):<5} "
            f"{row.elapsed_ms:8.0f} {str(row.status_code or '-'):>6} "
            f"{row.content_chars:8} {row.links:6}  {title}"
        )
        if row.error:
            print(f"           error: {row.error[:120]}")


def _summarize(rows: list[ScrapeMetrics]) -> list[dict[str, Any]]:
    by_engine: dict[str, list[ScrapeMetrics]] = {}
    for row in rows:
        by_engine.setdefault(row.engine, []).append(row)

    summary: list[dict[str, Any]] = []
    for engine, engine_rows in sorted(by_engine.items()):
        ok_rows = [r for r in engine_rows if r.ok]
        domain_rows = [r for r in engine_rows if r.source_id != "smoke-example"]
        domain_ok = [r for r in domain_rows if r.ok]
        avg_ms = sum(r.elapsed_ms for r in ok_rows) / len(ok_rows) if ok_rows else None
        summary.append(
            {
                "engine": engine,
                "runs": len(engine_rows),
                "success_rate": len(ok_rows) / len(engine_rows) if engine_rows else 0.0,
                "domain_success_rate": len(domain_ok) / len(domain_rows)
                if domain_rows
                else 0.0,
                "avg_elapsed_ms": avg_ms,
                "avg_content_chars": sum(r.content_chars for r in ok_rows) / len(ok_rows)
                if ok_rows
                else 0,
                "total_links": sum(r.links for r in ok_rows),
            }
        )
    return summary


def recommend(summary: list[dict[str, Any]]) -> str:
    if not summary:
        return "No benchmark data."

    def score(item: dict[str, Any]) -> float:
        domain = float(item.get("domain_success_rate") or 0.0)
        chars = float(item.get("avg_content_chars") or 0.0)
        latency = float(item.get("avg_elapsed_ms") or 60_000.0)
        links = float(item.get("total_links") or 0.0)
        return domain * 1_000_000 + chars * 2 + links * 50 - latency

    ranked = sorted(summary, key=score, reverse=True)
    best = ranked[0]["engine"]
    notes = {
        "firecrawl": (
            "Best fit when you want scrape + map + crawl behind one API, Markdown output, "
            "and local (:3002) parity with the vendored stack."
        ),
        "crawl4ai": (
            "Strong in-process Playwright crawler with Markdown; good without a sidecar service."
        ),
        "crawlee": (
            "Solid Playwright queues; body text only in this harness (no native Markdown/map)."
        ),
    }
    return f"Recommended engine: {best}. {notes.get(best, '')}"


@dataclass
class CompareOptions:
    config: Path = field(default_factory=lambda: DEFAULT_SOURCES)
    engines: list[str] = field(default_factory=lambda: list(ENGINE_HANDLERS))
    source_ids: list[str] | None = None
    out_dir: Path | None = None


async def run_compare_async(opts: CompareOptions) -> tuple[list[ScrapeMetrics], Path]:
    config = _load_sources(opts.config)
    defaults = config.get("defaults") or {}
    timeout_ms = int(defaults.get("timeout_ms", 60000))

    unknown = [name for name in opts.engines if name not in ENGINE_HANDLERS]
    if unknown:
        raise ValueError(f"Unknown engines: {', '.join(unknown)}")

    run_dir = opts.out_dir or new_run_dir()
    run_dir.mkdir(parents=True, exist_ok=True)

    rows: list[ScrapeMetrics] = []
    for source in config.get("sources") or []:
        if not isinstance(source, dict):
            continue
        source_id = str(source.get("id") or "")
        url = source.get("url")
        if not source_id or not url:
            continue
        if opts.source_ids and source_id not in opts.source_ids:
            continue
        if "scrape" not in (source.get("tests") or ["scrape"]):
            continue

        print(f"\n== {source_id} {url}")
        for engine in opts.engines:
            print(f"  [{engine}] ...", flush=True)
            row = await ENGINE_HANDLERS[engine](source_id, url, timeout_ms)
            rows.append(row)

    summary = _summarize(rows)
    payload = {
        "config": str(opts.config),
        "timeout_ms": timeout_ms,
        "engines": opts.engines,
        "results": [r.to_dict() for r in rows],
        "summary": summary,
        "recommendation": recommend(summary),
    }
    write_json(run_dir / "compare.json", payload)
    return rows, run_dir


def run_compare(opts: CompareOptions) -> int:
    _ensure_compare_env()
    rows, run_dir = asyncio.run(run_compare_async(opts))
    print("\n")
    _print_table(rows)
    summary = _summarize(rows)
    print("\nEngine summary (domain sources weigh recommendation):")
    for item in summary:
        avg_ms = item["avg_elapsed_ms"]
        avg_ms_str = f"{avg_ms:.0f}" if avg_ms is not None else "-"
        print(
            f"  {item['engine']}: success={item['success_rate']:.0%} "
            f"domain={item['domain_success_rate']:.0%} "
            f"avg_ms={avg_ms_str} avg_chars={item['avg_content_chars']:.0f}"
        )
    rec = recommend(summary)
    print(f"\n{rec}")
    print(f"\nwrote: {run_dir / 'compare.json'}")
    failed = [r for r in rows if not r.ok]
    return 0 if not failed else 1


def add_compare_parser(sub: argparse._SubParsersAction) -> None:
    parser = sub.add_parser(
        "compare",
        help="Benchmark seed scrapes across Firecrawl, Crawl4AI, and Crawlee",
    )
    parser.add_argument("--config", default=str(DEFAULT_SOURCES))
    parser.add_argument(
        "--engines",
        default="firecrawl,crawl4ai,crawlee",
        help="Comma-separated engines to run",
    )
    parser.add_argument("--source", action="append", dest="sources", help="Limit to source id")
    parser.add_argument("--out", help="Output directory (default: new data/runs stamp)")
    parser.set_defaults(func=cmd_compare)


def cmd_compare(args: argparse.Namespace) -> int:
    engines = [part.strip() for part in args.engines.split(",") if part.strip()]
    try:
        opts = CompareOptions(
            config=Path(args.config),
            engines=engines,
            source_ids=args.sources,
            out_dir=Path(args.out) if args.out else None,
        )
        return run_compare(opts)
    except ImportError as exc:
        print(
            "Compare extras are not installed. Run: uv pip install -e \".[compare]\" "
            "&& python -m playwright install chromium",
            file=sys.stderr,
        )
        print(f"error: {exc}", file=sys.stderr)
        return 1