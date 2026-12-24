#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/vendor/firecrawl/apps/local/target/release/firecrawl-local"
PID_FILE="$ROOT/data/firecrawl-local.pid"
LOG_FILE="$ROOT/data/firecrawl-local.log"

if [[ ! -x "$BIN" ]]; then
  echo "firecrawl-local is not built. Run scripts/bootstrap.sh first." >&2
  exit 1
fi

mkdir -p "$ROOT/data"

if curl -sf -m 2 http://127.0.0.1:3002/health >/dev/null; then
  echo "firecrawl-local already running on http://127.0.0.1:3002"
  exit 0
fi

if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "firecrawl-local already running (pid $(cat "$PID_FILE"))"
  exit 0
fi

export FIRECRAWL_CLOUD="${FIRECRAWL_CLOUD:-off}"
export FIRECRAWL_CHROME_PATH="${FIRECRAWL_CHROME_PATH:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
# A plain browser user agent: the default names "FirecrawlLocal" and some sites
# (Zillow) wall it instantly, even though the page renders fine otherwise.
export FIRECRAWL_LOCAL_USER_AGENT="${FIRECRAWL_LOCAL_USER_AGENT:-Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36}"

nohup "$BIN" serve --host 127.0.0.1 --port 3002 >"$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"
disown || true
echo "started firecrawl-local pid $(cat "$PID_FILE")"
