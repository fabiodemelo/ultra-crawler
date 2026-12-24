#!/usr/bin/env bash
# Start Firecrawl if needed, then open Ultra - Web Crawler.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
mkdir -p "$ROOT/data"
LOG="$ROOT/data/desktop-launch.log"
URL="http://127.0.0.1:8765/"

notify() {
  osascript -e "display alert \"Ultra - Web Crawler\" message \"$1\"" >/dev/null 2>&1 || true
}

if [[ -f "$ROOT/.venv/bin/activate" ]]; then
  # shellcheck disable=SC1091
  source "$ROOT/.venv/bin/activate"
fi

if ! "$ROOT/scripts/start-local.sh" >>"$LOG" 2>&1; then
  notify "Firecrawl Local could not start. See data/desktop-launch.log."
  exit 1
fi

if curl -sf -m 2 "${URL}api/health" >/dev/null; then
  ICON="$ROOT/crawler/desktop_ui/icon.png" python - <<'PY'
import os

import webview

icon = os.environ.get("ICON", "")

def set_dock_icon() -> None:
    try:
        from AppKit import NSApplication, NSImage

        image = NSImage.alloc().initWithContentsOfFile_(icon)
        if image is not None:
            NSApplication.sharedApplication().setApplicationIconImage_(image)
    except Exception:
        pass

webview.create_window(
    title="Ultra - Web Crawler",
    url="http://127.0.0.1:8765/",
    width=1320,
    height=860,
    min_size=(960, 640),
    background_color="#090909",
    text_select=True,
)
webview.start(set_dock_icon, debug=False)
PY
  exit 0
fi

exec python -m crawler desktop --port 8765
