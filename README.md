# Ultra - Web Crawler

Server-side scanner for public RFP, real-estate, and auction pages. Firecrawl is vendored here as the first fetch/render engine so we can measure scrape, map, and crawl behavior before replacing bottlenecks with a faster in-house pipeline.

This project collects publicly reachable pages. It does not log into sites, solve CAPTCHAs, or bypass access controls.

## What is installed

- Firecrawl `v2.11.979` in `vendor/firecrawl`
- Self-hosted Firecrawl API on `http://127.0.0.1:3002`
- Python CLI that scrapes, maps, and crawls seed URLs in `config/sources.yaml`

Self-hosted Firecrawl includes fetch + Playwright rendering, crawl queues, and Markdown conversion. Cloud-only pieces such as Fire-engine anti-bot, screenshots, and Agent are not part of this stack.

## Setup

```bash
./scripts/bootstrap.sh
./scripts/start-local.sh
```

Use `./scripts/start-firecrawl.sh` for the full Docker stack when the machine has enough disk. On this laptop the Docker VM is nearly full, so the first tests run against Firecrawl Local, which serves the same v2 scrape/map/crawl API on port 3002.

Wait until `http://127.0.0.1:3002/health` responds.

## Tests

```bash
source .venv/bin/activate
python -m crawler desktop
# Native Grok-style window. Use --web to open in the browser instead.
python -m crawler smoke
python -m crawler scan
uv pip install -e ".[compare]"
python -m playwright install chromium
python -m crawler compare
python -m crawler listings
python -m crawler listings --source gsa-auctions
# GSA Auctions is the first source that returns actual item URLs.
```

Results land in `data/runs/<timestamp>/`.

## Useful commands

```bash
python -m crawler scrape https://example.com
python -m crawler map https://gsaauctions.gov --limit 15
python -m crawler crawl https://example.com --limit 3
./scripts/stop-firecrawl.sh
```

Keep the unauthenticated Firecrawl API on localhost. Add authentication, TLS, and persistence before exposing it on a server.
