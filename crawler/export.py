"""Export the current crawl as CSV, HTML, or PDF."""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from html import escape
from typing import Any
from urllib.parse import urlparse

from crawler.extract import STANDARD_LISTING_FIELDS, align_listing_fields

EXPORT_SKIP = {"markdown", "preview", "detail"}
PREFERRED_COLUMNS = (
    "id",
    "title",
    "description",
    "price",
    "url",
    *STANDARD_LISTING_FIELDS,
    "source",
    "kind",
)


def _kind_label(kind: Any) -> str:
    value = str(kind or "")
    if not value or value == "page":
        return value
    try:
        from crawler.types import list_types

        names = {item["id"]: item["name"] for item in list_types()}
    except Exception:
        return value
    parts = [part.strip() for part in value.split(",") if part.strip()]
    if len(parts) > 1:
        return ", ".join(names.get(part, part) for part in parts)
    return names.get(value, value)


def _site_name(snapshot: dict[str, Any]) -> str:
    source = snapshot.get("source") if isinstance(snapshot.get("source"), dict) else {}
    name = str((source or {}).get("name") or "").strip()
    if name:
        return name
    host = urlparse(str(snapshot.get("url") or "")).netloc.removeprefix("www.")
    return host or "site"


def export_filename(snapshot: dict[str, Any], ext: str) -> str:
    site = re.sub(r'[\\/:*?"<>|]+', " ", _site_name(snapshot))
    site = re.sub(r"\s+", " ", site).strip() or "site"
    stamp = datetime.now().strftime("%Y-%m-%d")
    suffix = ext.lstrip(".")
    return f"Ultra - {site} - {stamp}.{suffix}"


def _listing_items(snapshot: dict[str, Any]) -> list[dict[str, str]]:
    listings = [dict(item) for item in (snapshot.get("listings") or []) if isinstance(item, dict)]
    if listings:
        align_listing_fields(listings)
        return listings
    pages = []
    for page in snapshot.get("pages") or []:
        if not isinstance(page, dict):
            continue
        pages.append(
            {
                "id": "",
                "title": str(page.get("title") or ""),
                "description": str(page.get("preview") or "")[:240],
                "url": str(page.get("url") or ""),
                "source": "",
                "kind": "page",
            }
        )
    align_listing_fields(pages)
    return pages


def _columns(rows: list[dict[str, str]]) -> list[str]:
    seen: list[str] = []
    for key in PREFERRED_COLUMNS:
        if key not in seen:
            seen.append(key)
    extras: list[str] = []
    for row in rows:
        for key in row:
            if key in EXPORT_SKIP or key in seen or key in extras:
                continue
            extras.append(key)
    extras.sort()
    return seen + extras


def _rows(snapshot: dict[str, Any]) -> tuple[list[str], list[dict[str, str]]]:
    items = _listing_items(snapshot)
    columns = _columns(items)
    rows: list[dict[str, str]] = []
    for item in items:
        row = {column: str(item.get(column) or "") for column in columns}
        if "kind" in row:
            row["kind"] = _kind_label(item.get("kind"))
        rows.append(row)
    return columns, rows


def export_csv(snapshot: dict[str, Any]) -> bytes:
    columns, rows = _rows(snapshot)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def export_html(snapshot: dict[str, Any]) -> bytes:
    columns, rows = _rows(snapshot)
    host = escape(_site_name(snapshot))
    generated = datetime.now().strftime("%Y-%m-%d")
    visible = [column for column in columns if column != "kind"]
    head = "".join(f"<th>{escape(column.replace('_', ' ').title())}</th>" for column in visible)
    body = []
    for row in rows:
        cells = []
        for column in visible:
            value = row.get(column) or ""
            if column == "url" and value:
                cells.append(f"<td><a href=\"{escape(value)}\">{escape(value)}</a></td>")
            else:
                cells.append(f"<td>{escape(value)}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    items = "\n".join(body)
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Ultra - {host} - {generated}</title>
  <style>
    body {{ font: 15px/1.45 -apple-system, sans-serif; margin: 32px; color: #161616; }}
    h1 {{ margin: 0 0 6px; }}
    p {{ color: #555; }}
    table {{ border-collapse: collapse; width: 100%; }}
    th, td {{ border-bottom: 1px solid #ddd; text-align: left; padding: 8px 6px; vertical-align: top; }}
    a {{ color: #b34712; }}
  </style>
</head>
<body>
  <h1>Ultra - {host}</h1>
  <p>{len(rows)} items · {generated}</p>
  <table>
    <thead><tr>{head}</tr></thead>
    <tbody>
      {items or f"<tr><td colspan='{max(len(visible), 1)}'>No items in this run.</td></tr>"}
    </tbody>
  </table>
</body>
</html>
"""
    return html.encode("utf-8")


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def export_pdf(snapshot: dict[str, Any]) -> bytes:
    _columns_unused, rows = _rows(snapshot)
    lines = [
        f"Ultra - {_site_name(snapshot)}",
        str(snapshot.get("url") or ""),
        f"{len(rows)} items",
        "",
    ]
    for row in rows[:80]:
        title = (row.get("title") or row.get("id") or "Untitled")[:90]
        lines.append(title)
        if row.get("description"):
            lines.append(row["description"][:110])
        if row.get("price"):
            lines.append(row["price"][:40])
        lines.append((row.get("url") or "")[:110])
        lines.append("")
    content_lines = ["BT", "/F1 11 Tf", "50 760 Td", "14 TL"]
    for index, line in enumerate(lines):
        safe = _pdf_escape(line.encode("latin-1", "replace").decode("latin-1"))
        if index:
            content_lines.append("T*")
        content_lines.append(f"({safe}) Tj")
    content_lines.append("ET")
    stream = "\n".join(content_lines).encode("latin-1")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        b"4 0 obj << /Length %d >> stream\n" % len(stream) + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    output = io.BytesIO()
    output.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(output.tell())
        output.write(obj)
    xref = output.tell()
    output.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    output.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.write(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.write(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return output.getvalue()


EXPORTERS = {
    "csv": ("text/csv; charset=utf-8", "ultra-listings.csv", export_csv),
    "html": ("text/html; charset=utf-8", "ultra-listings.html", export_html),
    "pdf": ("application/pdf", "ultra-listings.pdf", export_pdf),
}
