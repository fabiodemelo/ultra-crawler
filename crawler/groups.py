"""User-created site groups for the desktop catalog."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from crawler.store import project_root, write_json

SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")
MAX_NAME = 40
RESERVED_NAMES = {"all"}


def groups_path() -> Path:
    return project_root() / "data" / "groups.json"


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:48] or "group"


def _unique_id(name: str, existing: set[str]) -> str:
    base = _slug(name)
    candidate = base
    index = 2
    while candidate in existing or candidate == "all":
        candidate = f"{base}-{index}"
        index += 1
    return candidate


def _clean_name(value: Any) -> str:
    name = str(value or "").strip()
    if not name:
        raise ValueError("Enter a group name")
    if len(name) > MAX_NAME:
        raise ValueError(f"Group name must be {MAX_NAME} characters or fewer")
    if name.casefold() in RESERVED_NAMES:
        raise ValueError("All is reserved for the full site list")
    return name


def _name_taken(name: str, items: list[dict[str, Any]], skip_id: str = "") -> bool:
    needle = name.casefold()
    return any(item["id"] != skip_id and str(item.get("name") or "").casefold() == needle for item in items)


def normalize_group(payload: dict[str, Any], *, existing_ids: set[str], group_id: str = "") -> dict[str, Any]:
    name = _clean_name(payload.get("name"))
    chosen_id = group_id or str(payload.get("id") or "").strip().lower()
    if chosen_id:
        if not SAFE_ID.match(chosen_id) or chosen_id == "all":
            raise ValueError("Group id is invalid")
        if not group_id and chosen_id in existing_ids:
            raise ValueError("That group already exists")
    else:
        chosen_id = _unique_id(name, existing_ids)
    return {"id": chosen_id, "name": name}


def load_groups() -> list[dict[str, Any]]:
    path = groups_path()
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Could not read groups") from exc
    raw_items = payload.get("groups") if isinstance(payload, dict) else payload
    if not isinstance(raw_items, list):
        raise ValueError("Could not read groups")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        try:
            item = normalize_group(raw, existing_ids=seen, group_id=str(raw.get("id") or "").strip().lower())
        except ValueError:
            continue
        if item["id"] in seen or _name_taken(item["name"], items):
            continue
        seen.add(item["id"])
        items.append(item)
    return items


def save_groups(items: list[dict[str, Any]]) -> None:
    write_json(groups_path(), {"groups": items})


def list_groups() -> list[dict[str, Any]]:
    return load_groups()


def group_ids() -> set[str]:
    return {item["id"] for item in load_groups()}


def get_group(group_id: str) -> dict[str, Any] | None:
    chosen = str(group_id or "").strip().lower()
    return next((item for item in load_groups() if item["id"] == chosen), None)


def create_group(payload: dict[str, Any]) -> dict[str, Any]:
    items = load_groups()
    item = normalize_group(payload, existing_ids={entry["id"] for entry in items})
    if _name_taken(item["name"], items):
        raise ValueError("That group name is already used")
    items.append(item)
    save_groups(items)
    return item


def update_group(group_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    items = load_groups()
    index = next((i for i, item in enumerate(items) if item["id"] == group_id), None)
    if index is None:
        raise KeyError(group_id)
    item = normalize_group({"name": payload.get("name"), "id": group_id}, existing_ids=set(), group_id=group_id)
    if _name_taken(item["name"], items, skip_id=group_id):
        raise ValueError("That group name is already used")
    items[index] = item
    save_groups(items)
    return item


def delete_group(group_id: str) -> dict[str, Any]:
    items = load_groups()
    if not any(item["id"] == group_id for item in items):
        raise KeyError(group_id)
    from crawler.sites import unassign_group

    moved = unassign_group(group_id)
    save_groups([item for item in items if item["id"] != group_id])
    return {"ok": True, "id": group_id, "moved": moved}
