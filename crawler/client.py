"""Thin Firecrawl client pointed at the local self-hosted API."""

from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv
from firecrawl import Firecrawl

load_dotenv()


def api_url() -> str:
    return os.environ.get("FIRECRAWL_API_URL", "http://127.0.0.1:3002").rstrip("/")


def make_client(timeout: float = 90.0) -> Firecrawl:
    kwargs: dict[str, Any] = {"api_url": api_url(), "timeout": timeout}
    api_key = os.environ.get("FIRECRAWL_API_KEY", "").strip()
    if api_key:
        kwargs["api_key"] = api_key
    return Firecrawl(**kwargs)
