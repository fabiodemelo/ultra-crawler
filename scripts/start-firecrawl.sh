#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FIRECRAWL_DIR="$ROOT/vendor/firecrawl"

if [[ ! -f "$FIRECRAWL_DIR/docker-compose.yaml" ]]; then
  echo "Firecrawl source is missing. Run scripts/bootstrap.sh first." >&2
  exit 1
fi

if [[ ! -f "$FIRECRAWL_DIR/.env" ]]; then
  echo "Firecrawl .env is missing. Run scripts/bootstrap.sh first." >&2
  exit 1
fi

cd "$FIRECRAWL_DIR"
docker compose up --build -d
docker compose ps --all
