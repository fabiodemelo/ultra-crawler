"""Managed site types for the desktop catalog."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from crawler.store import project_root, write_json

DEFAULT_TYPES = [
    {"id": "rfp", "name": "RFP"},
    {"id": "real-estate", "name": "Real estate"},
    {"id": "auction", "name": "Auction"},
    {"id": "custom", "name": "Custom"},
]
SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")
MAX_NAME = 40


def types_path() -> Path:
    return project_root() / "data" / "types.json"


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:48] or "type"


def _unique_id(name: str, existing: set[str]) -> str:
    base = _slug(name)
    candidate = base
    index = 2
    while candidate in existing:
        candidate = f"{base}-{index}"
        index += 1
    return candidate


def _clean_name(value: Any) -> str:
    name = str(value or "").strip()
    if not name:
        raise ValueError("Enter a type name")
    if len(name) > MAX_NAME:
        raise ValueError(f"Type name must be {MAX_NAME} characters or fewer")
    return name


def _name_taken(name: str, items: list[dict[str, Any]], skip_id: str = "") -> bool:
    needle = name.casefold()
    return any(item["id"] != skip_id and str(item.get("name") or "").casefold() == needle for item in items)


def normalize_type(payload: dict[str, Any], *, existing_ids: set[str], type_id: str = "") -> dict[str, Any]:
    name = _clean_name(payload.get("name"))
    chosen_id = type_id or str(payload.get("id") or "").strip().lower()
    if chosen_id:
        if not SAFE_ID.match(chosen_id):
            raise ValueError("Type id is invalid")
        if not type_id and chosen_id in existing_ids:
            raise ValueError("That type already exists")
    else:
        chosen_id = _unique_id(name, existing_ids)
    return {"id": chosen_id, "name": name}


def _seed_types() -> list[dict[str, Any]]:
    return [dict(item) for item in DEFAULT_TYPES]


def load_types() -> list[dict[str, Any]]:
    path = types_path()
    if not path.exists():
        items = _seed_types()
        save_types(items)
        return items
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Could not read types") from exc
    raw_items = payload.get("types") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        raise ValueError("Could not read types")
    if not raw_items:
        items = _seed_types()
        save_types(items)
        return items
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        try:
            item = normalize_type(raw, existing_ids=seen, type_id=str(raw.get("id") or "").strip().lower())
        except ValueError:
            continue
        if item["id"] in seen or _name_taken(item["name"], items):
            continue
        seen.add(item["id"])
        items.append(item)
    if not items:
        raise ValueError("Could not read types")
    return items


def save_types(items: list[dict[str, Any]]) -> None:
    write_json(types_path(), {"types": items})


def list_types() -> list[dict[str, Any]]:
    return load_types()


def type_ids() -> set[str]:
    return {item["id"] for item in load_types()}


def fallback_kind() -> str:
    ids = [item["id"] for item in load_types()]
    if "custom" in ids:
        return "custom"
    return ids[0] if ids else "custom"


def get_type(type_id: str) -> dict[str, Any] | None:
    return next((item for item in load_types() if item["id"] == type_id), None)


def create_type(payload: dict[str, Any]) -> dict[str, Any]:
    items = load_types()
    item = normalize_type(payload, existing_ids={entry["id"] for entry in items})
    if _name_taken(item["name"], items):
        raise ValueError("That type name is already used")
    items.append(item)
    save_types(items)
    return item


def update_type(type_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    items = load_types()
    index = next((i for i, item in enumerate(items) if item["id"] == type_id), None)
    if index is None:
        raise KeyError(type_id)
    item = normalize_type({"name": payload.get("name"), "id": type_id}, existing_ids=set(), type_id=type_id)
    if _name_taken(item["name"], items, skip_id=type_id):
        raise ValueError("That type name is already used")
    items[index] = item
    save_types(items)
    return item


def delete_type(type_id: str) -> dict[str, Any]:
    items = load_types()
    if not any(item["id"] == type_id for item in items):
        raise KeyError(type_id)
    if len(items) <= 1:
        raise ValueError("Keep at least one type")
    kept = [item for item in items if item["id"] != type_id]
    fallback = "custom" if any(item["id"] == "custom" for item in kept) else kept[0]["id"]
    from crawler.sites import reassign_kind

    moved = reassign_kind(type_id, fallback)
    save_types(kept)
    return {"ok": True, "id": type_id, "moved": moved, "fallback": fallback}
