"""Export the current crawl as CSV, HTML, or PDF."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from html import escape
from typing import Any


def _rows(snapshot: dict[str, Any]) -> list[dict[str, str]]:
    listings = snapshot.get("listings") or []
    if listings:
        return [
            {
                "id": str(item.get("id") or ""),
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "source": str(item.get("source") or ""),
                "kind": str(item.get("kind") or ""),
            }
            for item in listings
        ]
    return [
        {
            "id": "",
            "title": str(page.get("title") or ""),
            "url": str(page.get("url") or ""),
            "source": "",
            "kind": "page",
        }
        for page in snapshot.get("pages") or []
    ]


def export_csv(snapshot: dict[str, Any]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["id", "title", "url", "source", "kind"])
    writer.writeheader()
    writer.writerows(_rows(snapshot))
    return buffer.getvalue().encode("utf-8")


def export_html(snapshot: dict[str, Any]) -> bytes:
    rows = _rows(snapshot)
    host = escape(str(snapshot.get("url") or "Ultra - Web Crawler"))
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    items = "\n".join(
        "<tr>"
        f"<td>{escape(row['title'] or row['id'] or 'Untitled')}</td>"
        f"<td><a href=\"{escape(row['url'])}\">{escape(row['url'])}</a></td>"
        f"<td>{escape(row['kind'])}</td>"
        "</tr>"
        for row in rows
    )
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Ultra - Web Crawler export · {host}</title>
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
  <h1>Ultra - Web Crawler export</h1>
  <p>{host} · {len(rows)} items · {generated}</p>
  <table>
    <thead><tr><th>Title</th><th>URL</th><th>Kind</th></tr></thead>
    <tbody>
      {items or "<tr><td colspan='3'>No items in this run.</td></tr>"}
    </tbody>
  </table>
</body>
</html>
"""
    return html.encode("utf-8")


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def export_pdf(snapshot: dict[str, Any]) -> bytes:
    rows = _rows(snapshot)
    lines = [
        "Ultra - Web Crawler export",
        str(snapshot.get("url") or ""),
        f"{len(rows)} items",
        "",
    ]
    for row in rows[:80]:
        title = (row["title"] or row["id"] or "Untitled")[:90]
        lines.append(title)
        lines.append(row["url"][:110])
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
