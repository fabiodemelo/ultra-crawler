"""Thin Firecrawl client pointed at the local self-hosted API."""

from __future__ import annotations

import os
import subprocess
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


def api_url() -> str:
    return os.environ.get("FIRECRAWL_API_URL", "http://127.0.0.1:3002").rstrip("/")


def make_client(timeout: float = 90.0) -> Firecrawl:
    kwargs: dict[str, Any] = {"api_url": api_url(), "timeout": timeout}
    api_key = os.environ.get("FIRECRAWL_API_KEY", "").strip()
    if api_key:
        kwargs["api_key"] = api_key
    return Firecrawl(**kwargs)


def restart_local_engine(timeout: float = 20.0) -> bool:
    """Kill Firecrawl Local and its Chrome helpers, then start a fresh engine."""
    with _RESTART_LOCK:
        stop = _ROOT / "scripts" / "stop-local.sh"
        start = _ROOT / "scripts" / "start-local.sh"
        if stop.exists():
            subprocess.run(["bash", str(stop)], cwd=_ROOT, check=False, capture_output=True)
        subprocess.run(["pkill", "-f", "firecrawl-local serve"], check=False, capture_output=True)
        subprocess.run(["pkill", "-f", "firecrawl-local-chrome"], check=False, capture_output=True)
        time.sleep(0.8)
        if start.exists():
            subprocess.run(["bash", str(start)], cwd=_ROOT, check=False, capture_output=True)
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                response = httpx.get(f"{api_url()}/health", timeout=2.0)
                if response.is_success:
                    return True
            except httpx.HTTPError:
                pass
            time.sleep(0.4)
        return False
