#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FIRECRAWL_DIR="$ROOT/vendor/firecrawl"
FIRECRAWL_TAG="${FIRECRAWL_TAG:-v2.11.979}"

if [[ ! -d "$FIRECRAWL_DIR/.git" ]]; then
  mkdir -p "$ROOT/vendor"
  git clone --depth 1 --branch "$FIRECRAWL_TAG" https://github.com/firecrawl/firecrawl.git "$FIRECRAWL_DIR"
fi

if [[ ! -f "$FIRECRAWL_DIR/.env" ]]; then
  password="$(openssl rand -hex 24)"
  cat > "$FIRECRAWL_DIR/.env" <<EOF
USE_DB_AUTHENTICATION=false
POSTGRES_USER=postgres
POSTGRES_PASSWORD=${password}
POSTGRES_DB=postgres
PORT=3002
EOF
fi

if [[ ! -f "$ROOT/.env" ]]; then
  cp "$ROOT/.env.example" "$ROOT/.env"
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required to create the Python environment." >&2
  exit 1
fi

uv venv --python 3.12 "$ROOT/.venv"
# shellcheck disable=SC1091
source "$ROOT/.venv/bin/activate"
uv pip install -e "$ROOT"

if command -v cargo >/dev/null 2>&1; then
  cargo build --release --manifest-path "$FIRECRAWL_DIR/apps/local/Cargo.toml"
else
  echo "cargo not found; skipping Firecrawl Local build." >&2
fi

echo "Bootstrap complete."
echo "Start Firecrawl Local with: $ROOT/scripts/start-local.sh"
echo "Or start the Docker stack with: $ROOT/scripts/start-firecrawl.sh"
