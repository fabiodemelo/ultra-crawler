"""Thin Firecrawl client pointed at the local self-hosted API."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from firecrawl import Firecrawl

load_dotenv()

_ROOT = Path(__file__).resolve().parent.parent
_RESTART_LOCK = threading.Lock()

ENGINE_PORT = 3002
ENGINE_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
ENGINE_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)
# Messages that mean the local engine process itself is gone, not that one
# page failed. These must trigger a restart, not burn the page-retry budget.
ENGINE_DOWN_BITS = (
    "connection refused",
    "max retries exceeded",
    "failed to establish a new connection",
    "connecterror",
    "connect error",
    "remote end closed connection",
)


def api_url() -> str:
    return os.environ.get("FIRECRAWL_API_URL", "http://127.0.0.1:3002").rstrip("/")


def make_client(timeout: float = 90.0) -> Firecrawl:
    kwargs: dict[str, Any] = {"api_url": api_url(), "timeout": timeout}
    api_key = os.environ.get("FIRECRAWL_API_KEY", "").strip()
    if api_key:
        kwargs["api_key"] = api_key
    return Firecrawl(**kwargs)


def engine_healthy(timeout: float = 2.0) -> bool:
    try:
        response = httpx.get(f"{api_url()}/health", timeout=timeout)
        return response.is_success
    except httpx.HTTPError:
        return False


def looks_engine_down(message: str) -> bool:
    """True when an error means the local engine process is unreachable."""
    lowered = str(message or "").lower()
    return any(bit in lowered for bit in ENGINE_DOWN_BITS)


def _engine_binary() -> Path | None:
    """Locate firecrawl-local: env override, bundled binary, then repo vendor.

    Mirrors crawler.desktop._engine_binary so restart works inside the
    frozen .app, where scripts/ does not exist.
    """
    override = os.environ.get("FIRECRAWL_LOCAL_BIN")
    if override and Path(override).exists():
        return Path(override)
    candidates = []
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidates.append(
            base / "vendor" / "firecrawl" / "apps" / "local" / "target" / "release" / "firecrawl-local"
        )
    candidates.append(
        _ROOT / "vendor" / "firecrawl" / "apps" / "local" / "target" / "release" / "firecrawl-local"
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def restart_local_engine(timeout: float = 30.0) -> bool:
    """Kill Firecrawl Local and its Chrome helpers, then start a fresh engine."""
    with _RESTART_LOCK:
        if engine_healthy(timeout=1.0):
            return True
        binary = _engine_binary()
        if binary is None:
            return False
        for pattern in ("firecrawl-local serve", "firecrawl-local-chrome"):
            subprocess.run(["pkill", "-f", pattern], check=False, capture_output=True)
        time.sleep(0.8)
        from crawler.store import project_root

        data_dir = project_root() / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env.setdefault("FIRECRAWL_CLOUD", "off")
        env.setdefault("FIRECRAWL_CHROME_PATH", ENGINE_CHROME)
        env.setdefault("FIRECRAWL_LOCAL_USER_AGENT", ENGINE_USER_AGENT)
        try:
            with open(data_dir / "firecrawl-local.log", "ab") as log:
                subprocess.Popen(
                    [str(binary), "serve", "--host", "127.0.0.1", "--port", str(ENGINE_PORT)],
                    stdout=log,
                    stderr=log,
                    start_new_session=True,
                    env=env,
                )
        except OSError:
            return False
        deadline = time.time() + timeout
        while time.time() < deadline:
            if engine_healthy(timeout=2.0):
                return True
            time.sleep(0.4)
        return False
