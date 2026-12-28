"""Turn crawled markdown and links into listing records."""

from __future__ import annotations

import json
import re
from html import unescape
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qs, urldefrag, urljoin, urlparse

MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
MARKDOWN_IMAGE = re.compile(r"!\[[^\]]*\]\((https?://[^)\s]+)\)")
OG_IMAGE = re.compile(
    r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
TITLE_TAG = re.compile(r"<title\b[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
OG_TITLE = re.compile(
    r'<meta[^>]+(?:property|name)=["\'](?:og:title|twitter:title)["\'][^>]+content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)
OG_TITLE_REV = re.compile(
    r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:title|twitter:title)["\']',
    re.IGNORECASE,
)
SKIP_IMAGE_BITS = (".svg", "favicon", "sprite", "logo", "icon", "pixel", "1x1", "placeholder", "blank", "spinner", "no-image", "noimage")
CASE_NUMBER = re.compile(r"Case #:\s*(\d{3}-\d{6})")
SKIP_TITLES = {
    "here",
    "click here",
    "read more",
    "learn more",
    "more",
    "view",
    "link",
    "details",
    "see more",
    "see details",
    "view details",
    "view listing",
    "open",
    "continue",
    "next",
    "previous",
    "back",
    "home",
    "explore",
    "explore service",
    "get started",
    "book a demo",
    "book a free audit",
}
WEAK_TITLE_PREFIXES = (
    "learn more",
    "read more",
    "see more",
    "see details",
    "view details",
    "click here",
    "get started",
    "get ",
    "explore ",
    "book a",
    "book your",
    "visit ",
    "browse ",
)
CTA_PREFIX = re.compile(
    r"^(?:get|explore|visit|see|view|open|browse|shop|buy)\s+",
    re.IGNORECASE,
)
CTA_SUFFIX = re.compile(r"\s+(?:free|now|today|service|more)$", re.IGNORECASE)
STANDARD_LISTING_FIELDS = (
    "title",
    "description",
    "price",
    "location",
    "beds",
    "baths",
    "sqft",
    "status",
    "date",
    "case_number",
    "image",
    "name",
    "email",
    "phone",
    "form",
)
PRICE_RE = re.compile(
    r"(?:from\s+)?(?:USD\s*)?(?:\$|£|€)\s?\d{1,3}(?:,\d{3})*(?:\.\d{2})?(?:\s*/\s*(?:mo|month|yr|year|wk|week))?"
    r"|\d{1,3}(?:,\d{3})*(?:\.\d{2})?\s*(?:USD|/mo|/month)",
    re.IGNORECASE,
)
BEDS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:bd|beds?|br|bedrooms?)\b", re.IGNORECASE)
BATHS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:ba|baths?|bathrooms?)\b", re.IGNORECASE)
SQFT_RE = re.compile(r"([\d,]+)\s*(?:sq\.?\s*ft\.?|sqft|square feet|ft\u00b2)", re.IGNORECASE)
LOCATION_RE = re.compile(r"\b([A-Z][a-zA-Z .'-]{1,40},\s*[A-Z]{2})(?:\s+\d{5})?\b")
DATE_RE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\s+\d{1,2},?\s+\d{4}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b"
)
LABEL_LINE = re.compile(r"^([A-Za-z][A-Za-z0-9 /#&'-]{1,28}):\s+(.{1,120})$")
HEADING_LINE = re.compile(r"^#{1,4}\s+(.+)$")
LABEL_ALIASES = {
    "price": "price",
    "list price": "price",
    "asking": "price",
    "rent": "price",
    "opening bid": "price",
    "opening price": "price",
    "property address": "location",
    "location": "location",
    "address": "location",
    "city": "location",
    "beds": "beds",
    "bedrooms": "beds",
    "baths": "baths",
    "bathrooms": "baths",
    "sqft": "sqft",
    "sq ft": "sqft",
    "square feet": "sqft",
    "status": "status",
    "date": "date",
    "posted": "date",
    "case": "case_number",
    "case number": "case_number",
    "case #": "case_number",
}
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s])\d{3}[-.\s]\d{4}(?!\d)"
)
VIDEO_HOST_BITS = (
    "youtube.com/",
    "youtu.be/",
    "vimeo.com/",
    "dailymotion.com/",
    "wistia.com/",
    "loom.com/",
)
VIDEO_FILE_BITS = (".mp4", ".webm", ".mov", ".m4v")
LINKEDIN_RE = re.compile(
    r"https?://(?:[\w.-]+\.)?linkedin\.com/(?:in|company|pub|school)/[^\s)\"'>]+",
    re.IGNORECASE,
)
SKIP_EMAIL_BITS = (
    "example.com",
    "sentry.io",
    "wixpress.com",
    "cloudflare.com",
    "schema.org",
    ".png",
    ".jpg",
    ".gif",
    ".webp",
    ".svg",
)
MAILTO_HREF = re.compile(r"mailto:([^\"'\s>?]+)", re.IGNORECASE)
TEL_HREF = re.compile(r"tel:([^\"'\s>]+)", re.IGNORECASE)
SCRIPT_STYLE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
FAKE_PHONE_DIGITS = {"0000000000", "1111111111", "1234567890", "5555555555"}


_NAV_LAST_SEGMENTS = {
    "faqs", "faq", "contact", "contact-us", "accessibility", "about", "about-us",
    "privacy", "privacy-policy", "terms", "terms-of-service", "login", "signin",
    "sign-in", "register", "home", "index", "search", "sitemap", "careers",
    "jobs", "press", "news", "blog", "portal", "home.html",
}


def flatten_links(raw: Any) -> list[str]:
    urls: list[str] = []
    if not raw:
        return urls
    if isinstance(raw, dict):
        for bucket in raw.values():
            urls.extend(flatten_links(bucket))
        return urls
    if not isinstance(raw, list):
        return urls
    for item in raw:
        if isinstance(item, str):
            urls.append(item)
        elif isinstance(item, dict):
            urls.append(item.get("url") or item.get("href") or "")
        else:
            urls.append(getattr(item, "url", "") or "")
    return [u for u in urls if u]


def normalize_url(url: str) -> str:
    cleaned, _frag = urldefrag(url.strip())
    return cleaned.rstrip("/")


def matches_any(url: str, patterns: list[str]) -> bool:
    return any(re.search(pattern, url, re.IGNORECASE) for pattern in patterns)


def extract_listings(
    *,
    markdown: str = "",
    html: str = "",
    raw_html: str = "",
    links: Any = None,
    patterns: list[str] | None = None,
    base_url: str = "",
) -> list[dict[str, str]]:
    """Collect listing-like URLs from markdown anchors, HTML cards, and raw links."""
    found: dict[str, dict[str, str]] = {}
    rules = patterns or [r"/"]
    site_wide = len(rules) == 1 and rules[0] in {r"/", "/"}

    def add(url: str, title: str = "", source: str = "", force: bool = False) -> None:
        if not url:
            return
        if url.startswith("/") and base_url:
            url = urljoin(base_url, url)
        if not url.startswith("http"):
            return
        url = normalize_url(url)
        path = urlparse(url).path.lower()
        if (
            "svg+xml" in url.lower()
            or "/image/" in path
            or path.endswith(
                (
                    ".jpg",
                    ".jpeg",
                    ".png",
                    ".gif",
                    ".webp",
                    ".svg",
                    ".ico",
                    ".css",
                    ".js",
                    ".mjs",
                    ".woff",
                    ".woff2",
                    ".mp4",
                    ".webm",
                    ".zip",
                    ".dmg",
                    ".pkg",
                    ".exe",
                    ".msi",
                    ".apk",
                )
            )
        ):
            return
        if not force and not matches_any(url, rules):
            # Cross-host card links with a real title are external originals
            # (a county index linking to the auction site's detail page).
            # Same-host URLs still need a pattern match, and nav links
            # (FAQs, Contact, ...) are not detail pages. Detail titles
            # carry a street number, parcel id, or comma address.
            if not useful_title(title) or not base_url:
                return
            if urlparse(url).netloc == urlparse(base_url).netloc:
                return
            if not any(ch.isdigit() for ch in title) and "," not in title:
                return
            segments = [part for part in urlparse(url).path.split("/") if part]
            # Single-segment detail pages (PRC.aspx?key=123) are fine when
            # the query carries an identifier; plain nav paths are not.
            has_query_id = any(re.search(r"\d", value) for values in parse_qs(urlparse(url).query).values() for value in values)
            if segments[-1].lower().rstrip(".html") in _NAV_LAST_SEGMENTS:
                return
            if len(segments) < 2 and not has_query_id:
                return
        current = found.get(url)
        clean_title = useful_title(title)
        if current is None:
            found[url] = {"url": url, "title": clean_title, "source": source}
            return
        if better_title(current.get("title") or "", clean_title, url):
            current["title"] = clean_title

    for title, href in MARKDOWN_LINK.findall(markdown or ""):
        add(href, title, "markdown")
    # rawHtml keeps the full DOM (Firecrawl's html drops more <img> tags);
    # the card collector skips script/style content either way.
    for card in extract_html_cards(raw_html or html, base_url):
        add(
            card["url"],
            card.get("title") or "",
            "html",
            force=site_wide and bool(useful_title(card.get("title") or "")),
        )
        current = found.get(normalize_url(card["url"]))
        if current is not None:
            merge_listing_fields(current, card)
    for card in extract_markdown_cards(markdown or "", base_url):
        add(card["url"], card.get("title") or "", "card", force=site_wide)
        current = found.get(normalize_url(card["url"]))
        if current is not None:
            merge_listing_fields(current, card)
    for href in flatten_links(links):
        add(href, "", "links")
    for item in extract_case_listings(markdown or "", base_url):
        add(item["url"], item.get("title") or "", "case")
        current = found.get(normalize_url(item["url"]))
        if current is not None:
            merge_listing_fields(current, item)
    for item in json_ld_listings(raw_html or html or "", base_url):
        add(item["url"], item.get("title") or "", "json-ld", force=True)
        current = found.get(normalize_url(item["url"]))
        if current is not None:
            merge_listing_fields(current, item)
    for item in embedded_state_listings(raw_html or html or "", base_url):
        add(item["url"], item.get("title") or "", "state", force=True)
        current = found.get(normalize_url(item["url"]))
        if current is not None:
            merge_listing_fields(current, item)
    listings = list(found.values())
    enrich_listings(listings, markdown=markdown, html=html, page_url=base_url)
    return align_listing_fields(listings)


def extract_case_listings(markdown: str, base_url: str = "") -> list[dict[str, str]]:
    """HUD cards share one search URL, so build detail pages from case numbers."""
    host = urlparse(base_url).netloc.lower()
    if "hudhomestore.gov" not in host and "case #:" not in markdown.lower():
        return []
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    lines = markdown.splitlines()
    for index, line in enumerate(lines):
        match = CASE_NUMBER.search(line)
        if not match:
            continue
        case = match.group(1)
        if case in seen:
            continue
        seen.add(case)
        title = case
        for prev in reversed(lines[max(0, index - 8) : index]):
            clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", prev).strip()
            if clean and not clean.lower().startswith("case #") and "beds" not in clean.lower():
                if re.search(r"\d", clean) and "," not in clean:
                    title = clean
                    break
        nearby = "\n".join(lines[max(0, index - 8) : index + 8])
        record = {
            "url": f"https://www.hudhomestore.gov/propertydetails?caseNumber={case}",
            "title": title,
            "source": "case",
            "case_number": case,
        }
        record.update(fields_from_text(nearby))
        found.append(record)
    return found


JSON_LD_SCRIPT = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
LISTING_JSON_TYPES = {
    "Product",
    "RealEstateListing",
    "SingleFamilyResidence",
    "Apartment",
    "ApartmentComplex",
    "House",
    "Residence",
    "Offer",
    "JobPosting",
    "Event",
}


def _json_ld_nodes(html: str) -> list[dict[str, Any]]:
    """Parse embedded JSON-LD blocks into node dicts."""
    nodes: list[dict[str, Any]] = []
    for block in JSON_LD_SCRIPT.findall(html or ""):
        try:
            data = json.loads(block.strip())
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(data, list):
            nodes.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            graph = data.get("@graph")
            if isinstance(graph, list):
                nodes.extend(item for item in graph if isinstance(item, dict))
            else:
                nodes.append(data)
    return nodes


def _ld_types(node: dict[str, Any]) -> list[str]:
    value = node.get("@type")
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def _ld_first(node: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if node.get(key) not in (None, "", []):
            return node[key]
    return None


def _ld_offer(node: dict[str, Any]) -> dict[str, Any]:
    offers = node.get("offers")
    if isinstance(offers, dict):
        return offers
    if isinstance(offers, list) and offers and isinstance(offers[0], dict):
        return offers[0]
    return {}


def _ld_location(node: dict[str, Any]) -> str:
    address = _ld_first(node, "address")
    if isinstance(address, str):
        return address.strip()
    if isinstance(address, list) and address and isinstance(address[0], dict):
        address = address[0]
    if isinstance(address, dict):
        parts = [
            str(address.get("streetAddress") or "").strip(),
            str(address.get("addressLocality") or "").strip(),
        ]
        region = str(address.get("addressRegion") or "").strip()
        postal = str(address.get("postalCode") or "").strip()
        if region:
            parts.append(f"{region} {postal}".strip())
        elif postal:
            parts.append(postal)
        return ", ".join(part for part in parts if part)
    return ""


def _ld_sqft(node: dict[str, Any]) -> str:
    size = node.get("floorSize")
    if isinstance(size, dict):
        value = size.get("value")
        unit = str(size.get("unitText") or "").lower()
        if value is not None and ("sq" in unit or "foot" in unit or "ft" in unit):
            return str(value).strip()
        if value is not None:
            return str(value).strip()
    if isinstance(size, str):
        match = SQFT_RE.search(size)
        if match:
            return match.group(1)
    return ""


def _ld_fields(node: dict[str, Any]) -> dict[str, str]:
    """Map one JSON-LD node to listing fields."""
    fields: dict[str, str] = {}
    name = _ld_first(node, "name", "headline")
    if isinstance(name, str) and name.strip():
        fields["title"] = name.strip()
    description = _ld_first(node, "description")
    if isinstance(description, str) and description.strip():
        fields["description"] = description.strip()[:240]
    offer = _ld_offer(node)
    price = offer.get("price")
    if price not in (None, ""):
        fields["price"] = str(price).strip()
    availability = str(offer.get("availability") or "").rsplit("/", 1)[-1].replace("In", "in ", 1)
    if availability.strip():
        fields["status"] = availability.strip()
    image = _ld_first(node, "image", "thumbnailUrl")
    if isinstance(image, str) and _usable_image(image):
        fields["image"] = image.strip()
    elif isinstance(image, list):
        for item in image:
            if isinstance(item, str) and _usable_image(item):
                fields["image"] = item.strip()
                break
    location = _ld_location(node)
    if location:
        fields["location"] = location
    for key, field in (("numberOfBedrooms", "beds"), ("numberOfBathroomsTotal", "baths")):
        if node.get(key) not in (None, ""):
            fields[field] = str(node[key]).strip()
    sqft = _ld_sqft(node)
    if sqft:
        fields["sqft"] = sqft
    date = _ld_first(node, "datePosted", "dateCreated", "datePublished", "startDate")
    if isinstance(date, str) and date.strip():
        fields["date"] = date.strip()[:10]
    telephone = node.get("telephone")
    if isinstance(telephone, str) and telephone.strip():
        fields["phone"] = telephone.strip()
    email = node.get("email")
    if isinstance(email, str) and email.strip():
        fields["email"] = email.strip()
    return fields


def json_ld_listings(html: str, base_url: str = "") -> list[dict[str, str]]:
    """Listing records from JSON-LD typed nodes and ItemLists."""
    found: list[dict[str, str]] = []
    for node in _json_ld_nodes(html or ""):
        types = _ld_types(node)
        if "ItemList" in types:
            elements = node.get("itemListElement")
            if isinstance(elements, list):
                for element in elements:
                    if not isinstance(element, dict):
                        continue
                    item = element.get("item") if isinstance(element.get("item"), dict) else element
                    url = str(item.get("url") or item.get("@id") or "").strip()
                    if not url.startswith("http") and base_url:
                        url = urljoin(base_url, url) if url.startswith("/") else url
                    if url.startswith("http"):
                        record = {"url": normalize_url(url), "source": "json-ld"}
                        record.update(_ld_fields(item))
                        found.append(record)
            continue
        if not types or not set(types) & LISTING_JSON_TYPES:
            continue
        url = str(_ld_first(node, "url", "@id") or "").strip()
        if not url.startswith("http") and base_url and url.startswith("/"):
            url = urljoin(base_url, url)
        if not url.startswith("http"):
            continue
        record = {"url": normalize_url(url), "source": "json-ld"}
        record.update(_ld_fields(node))
        found.append(record)
    return found


STATE_JSON_SCRIPT = re.compile(
    r'<script[^>]+(?:type=["\']application/json["\']|id=["\'](?:__NEXT_DATA__|__PRELOADED_STATE__|__INITIAL_STATE__|__NUXT_DATA__|__APOLLO_STATE__|__SENTINEL_STATE__)["\'])[^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_STATE_BED_KEYS = {"numberofbedrooms", "beds", "bedroomcount", "bedrooms", "numbds", "numbeds", "bedroomscount"}
_STATE_BATH_KEYS = {"numberofbathroomstotal", "numberofbathrooms", "bathrooms", "bathcount", "numbaths", "bathroomscount"}
_STATE_SQFT_KEYS = {"livingarea", "squarefeet", "sqft", "livingareasqft", "interiorsqft"}
_STATE_PRICE_KEYS = {"listprice", "askingprice", "price", "rentamount", "monthlyrent"}
_STATE_DATE_KEYS = {"dateposted", "datelisted", "listeddate", "publishedat", "datecreated"}


def _state_number(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else str(value)
    text = str(value).strip().replace(",", "")
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return text
    return ""


def embedded_state_fields(html: str, url: str = "") -> dict[str, str]:
    """Listing fields from embedded state JSON (Next.js and friends).

    Walks each application/json script block once with a node budget, taking
    the first plausible value per field. Only fills fields the caller does
    not already have, so structured data and text extraction stay primary.
    """
    fields: dict[str, str] = {}
    for block in STATE_JSON_SCRIPT.findall(html or ""):
        try:
            data = json.loads(block.strip())
        except (json.JSONDecodeError, TypeError):
            continue
        budget = [20000]

        def walk(node: Any, depth: int = 0) -> None:
            if budget[0] <= 0 or depth > 10:
                return
            budget[0] -= 1
            if isinstance(node, dict):
                for key, value in node.items():
                    lowered = str(key).lower().replace("_", "").replace(" ", "")
                    if lowered in _STATE_BED_KEYS and not fields.get("beds"):
                        fields["beds"] = _state_number(value)
                    elif lowered in _STATE_BATH_KEYS and not fields.get("baths"):
                        fields["baths"] = _state_number(value)
                    elif lowered in _STATE_SQFT_KEYS and not fields.get("sqft"):
                        if isinstance(value, dict):
                            fields["sqft"] = _state_number(value.get("value"))
                        else:
                            fields["sqft"] = _state_number(value)
                    elif lowered in _STATE_PRICE_KEYS and not fields.get("price"):
                        if isinstance(value, dict):
                            fields["price"] = _state_number(value.get("value"))
                        elif isinstance(value, (int, float)) and not isinstance(value, bool):
                            fields["price"] = _state_number(value)
                    elif lowered in _STATE_DATE_KEYS and not fields.get("date"):
                        if isinstance(value, str) and value.strip():
                            fields["date"] = value.strip()[:10]
                    elif lowered == "address" and not fields.get("location"):
                        if isinstance(value, str) and value.strip():
                            fields["location"] = value.strip()
                        elif isinstance(value, dict):
                            parts = [
                                str(value.get("streetAddress") or value.get("street") or value.get("addressLine1") or "").strip(),
                                str(value.get("addressLocality") or value.get("city") or "").strip(),
                            ]
                            region = str(value.get("addressRegion") or value.get("state") or "").strip()
                            postal = str(value.get("postalCode") or value.get("zip") or "").strip()
                            if region:
                                parts.append(f"{region} {postal}".strip())
                            elif postal:
                                parts.append(postal)
                            fields["location"] = ", ".join(part for part in parts if part)
                    walk(value, depth + 1)
            elif isinstance(node, list):
                for item in node[:50]:
                    walk(item, depth + 1)
            elif isinstance(node, str) and len(node) > 20 and node[0] in "{[":
                # Sites like Zillow embed a JSON string inside the state
                # (gdpClientCache). Descend into it instead of skipping.
                try:
                    walk(json.loads(node), depth + 1)
                except (json.JSONDecodeError, TypeError):
                    pass
        walk(data)
        if len(fields) >= 6:
            break
    return {key: value for key, value in fields.items() if value}


_STATE_URL_KEYS = ("detailUrl", "detail_url", "url", "href", "link", "canonicalUrl")
_STATE_FIELD_KEYS = ("price", "address", "imgSrc", "image", "photo", "bedrooms", "beds", "bathrooms", "baths", "livingArea", "sqft", "squareFeet")


def _state_result_record(node: dict[str, Any], base_url: str) -> dict[str, str] | None:
    """A listing record from one embedded-state result dict, or None."""
    url = ""
    for key in _STATE_URL_KEYS:
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            url = value.strip()
            break
    if not url:
        return None
    if url.startswith("/") and base_url:
        url = urljoin(base_url, url)
    if not url.startswith("http"):
        return None
    if not any(key in node for key in _STATE_FIELD_KEYS):
        return None
    record: dict[str, str] = {"url": normalize_url(url), "source": "state"}
    title = node.get("address") or node.get("name") or node.get("title")
    if isinstance(title, str) and title.strip():
        record["title"] = title.strip()
        if "address" in node:
            record["location"] = title.strip()
    for key, field in (("price", "price"), ("bedrooms", "beds"), ("beds", "beds"),
                       ("bathrooms", "baths"), ("baths", "baths"),
                       ("livingArea", "sqft"), ("sqft", "sqft"), ("squareFeet", "sqft")):
        value = node.get(key)
        if value not in (None, "") and field not in record:
            record[field] = _state_number(value) or str(value).strip()
    for key in ("imgSrc", "image", "photo"):
        value = node.get(key)
        if isinstance(value, str) and _usable_image(value):
            record["image"] = value.strip()
            break
        if isinstance(value, dict):
            nested = value.get("src") or value.get("url")
            if isinstance(nested, str) and _usable_image(nested):
                record["image"] = nested.strip()
                break
    return record


def embedded_state_listings(html: str, base_url: str = "") -> list[dict[str, str]]:
    """Listing records from embedded state JSON result arrays.

    Next.js search pages (Zillow and friends) ship the whole first page of
    results in __NEXT_DATA__ even when only a few cards render in the HTML.
    Walks each application/json block once with a node budget.
    """
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    for block in STATE_JSON_SCRIPT.findall(html or ""):
        try:
            data = json.loads(block.strip())
        except (json.JSONDecodeError, TypeError):
            continue
        budget = [20000]

        def walk(node: Any, depth: int = 0) -> None:
            if budget[0] <= 0 or depth > 10:
                return
            budget[0] -= 1
            if isinstance(node, dict):
                record = _state_result_record(node, base_url)
                if record and record["url"] not in seen:
                    seen.add(record["url"])
                    found.append(record)
                for value in node.values():
                    walk(value, depth + 1)
            elif isinstance(node, list):
                for item in node[:200]:
                    walk(item, depth + 1)
        walk(data)
    return found


def json_ld_fields(html: str, url: str = "") -> dict[str, str]:
    """Best JSON-LD fields for this page: prefer a node pointing at it."""
    nodes = _json_ld_nodes(html or "")
    if not nodes:
        return {}
    target = normalize_url(url) if url else ""
    for node in nodes:
        node_url = str(_ld_first(node, "url", "@id") or "")
        if target and node_url and normalize_url(node_url) == target:
            return _ld_fields(node)
    for node in nodes:
        if set(_ld_types(node)) & LISTING_JSON_TYPES:
            return _ld_fields(node)
    for node in nodes:
        if _ld_offer(node).get("price") is not None or _ld_first(node, "name"):
            return _ld_fields(node)
    return {}


def _usable_image(url: str) -> bool:
    cleaned = url.strip()
    if not cleaned.startswith("http"):
        return False
    lowered = cleaned.lower()
    return not any(bit in lowered for bit in SKIP_IMAGE_BITS)


def extract_listing_image(
    *,
    markdown: str = "",
    html: str = "",
    metadata: dict[str, Any] | None = None,
    images: Any = None,
    base_url: str = "",
) -> str:
    """Pick a public photo URL from scrape metadata, HTML, or markdown."""
    meta = metadata or {}
    for key in ("og_image", "ogImage", "image", "twitter_image"):
        value = meta.get(key)
        if isinstance(value, str) and _usable_image(value):
            return value.strip()
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str) and _usable_image(item):
                    return item.strip()
    html_match = OG_IMAGE.search(html or "")
    if html_match and _usable_image(html_match.group(1)):
        return html_match.group(1).strip()
    for item in flatten_links(images) if isinstance(images, (list, dict)) else []:
        if _usable_image(item):
            return item.strip()
    for href in MARKDOWN_IMAGE.findall(markdown or ""):
        if _usable_image(href):
            return href
    # Last resort: first real photo <img> in the HTML. Assessors and
    # auction sites are full of UI icons, so require a photo hint or a
    # hash-like filename instead of taking the first <img> on the page.
    ui_bits = (
        "logo", "icon", "blank", "spacer", "pixel", "1x1", "banner", ".svg",
        "info", "button", "arrow", "close", "navigate", "minus", "plus",
        "report", "chevron", "dropdown", "calendar", "clock", "search",
        "user", "lock", "check", "email", "phone", "facebook", "twitter",
        "instagram", "youtube", "badge", "flag", "pin",
    )
    photo_hints = ("photo", "image", "img", "picture", "gallery", "upload", "media")
    for src in re.findall(r'<img\b[^>]+src=["\']([^"\']+)["\']', html or "", re.I):
        src = unescape(src)
        if src.startswith("data:"):
            continue
        lowered = src.lower()
        if any(bit in lowered for bit in ui_bits):
            continue
        # Hints must match the filename itself: every URL here lives under
        # /images/, which would otherwise satisfy the "img" hint for icons.
        filename = lowered.rsplit("/", 1)[-1]
        stem = filename.rsplit(".", 1)[0]
        if not any(hint in filename for hint in photo_hints) and len(stem) < 16:
            continue
        resolved = urljoin(base_url, src) if base_url and src.startswith("/") else src
        if _usable_image(resolved):
            return resolved.strip()
    return ""


def _query_tokens(intent: str) -> list[str]:
    return [token for token in re.split(r"[^a-z0-9]+", intent.lower()) if len(token) > 1]


def _matches_intent(text: str, intent: str) -> bool:
    tokens = _query_tokens(intent)
    if not tokens:
        return True
    haystack = text.lower()
    return all(token in haystack for token in tokens)


def extract_emails(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for match in EMAIL_RE.findall(text or ""):
        email = match.strip(".,;:()[]<>").lower()
        if email in seen or any(bit in email for bit in SKIP_EMAIL_BITS):
            continue
        seen.add(email)
        found.append(email)
    return found


def extract_phones(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for match in PHONE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", match)
        if len(digits) < 10 or digits in seen:
            continue
        if digits[-10:] in FAKE_PHONE_DIGITS or len(set(digits[-10:])) == 1:
            continue
        seen.add(digits)
        found.append(re.sub(r"\s+", " ", match).strip())
    return found


def _visible_html(html: str) -> str:
    cleaned = SCRIPT_STYLE.sub(" ", html or "")
    return unescape(re.sub(r"<[^>]+>", " ", cleaned))


def collect_page_contacts(
    *,
    title: str = "",
    markdown: str = "",
    html: str = "",
    native_emails: Any = None,
    native_phones: Any = None,
) -> dict[str, list[str]]:
    """Unique public emails and phone numbers from a page, not repeated footer hits."""
    visible = _visible_html(html)
    blob = f"{title}\n{markdown}\n{visible}"
    emails = extract_emails(blob)
    phones = extract_phones(blob)
    for item in flatten_links(native_emails) if isinstance(native_emails, (list, dict)) else []:
        candidate = str(item or "").strip().strip(".,;:()[]<>").lower()
        if candidate and "@" in candidate and not any(bit in candidate for bit in SKIP_EMAIL_BITS):
            if candidate not in emails:
                emails.append(candidate)
    for item in flatten_links(native_phones) if isinstance(native_phones, (list, dict)) else []:
        digits = re.sub(r"\D", "", str(item or ""))
        if len(digits) >= 10 and digits[-10:] not in FAKE_PHONE_DIGITS and len(set(digits[-10:])) > 1:
            if digits not in {re.sub(r"\D", "", phone) for phone in phones}:
                phones.append(str(item).strip())
    seen_emails = set(emails)
    seen_phones = {re.sub(r"\D", "", item) for item in phones}
    for raw in MAILTO_HREF.findall(html or ""):
        for email in extract_emails(raw.replace("%40", "@")):
            if email not in seen_emails:
                seen_emails.add(email)
                emails.append(email)
    for raw in TEL_HREF.findall(html or ""):
        digits = re.sub(r"\D", "", raw)
        if len(digits) < 10 or digits in seen_phones or digits[-10:] in FAKE_PHONE_DIGITS:
            continue
        seen_phones.add(digits)
        phones.append(raw.strip())
    return {"emails": emails, "phones": phones}


def extract_contact_name(markdown: str, title: str = "") -> str:
    patterns = (
        r"(?:contact(?: person)?|name|attn)\s*[:\-]\s*([A-Z][A-Za-z .'-]{2,60})",
    )
    for line in (markdown or "").splitlines():
        clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line).strip()
        for pattern in patterns:
            match = re.search(pattern, clean, re.IGNORECASE)
            if match:
                return re.sub(r"\s+", " ", match.group(1)).strip()
    return ""


def extract_contact_form(url: str, markdown: str, html: str, links: Any = None) -> str:
    path = urlparse(url).path.lower()
    text = f"{markdown}\n{html}".lower()
    if any(bit in path for bit in ("/contact", "/contact-us", "/contactus")):
        return url
    if "<form" in (html or "").lower() and any(bit in text for bit in ("contact", "message", "email")):
        return url
    for href in flatten_links(links) + [item[1] for item in MARKDOWN_LINK.findall(markdown or "")]:
        lowered = href.lower()
        if any(bit in lowered for bit in ("/contact", "contact-us", "contactus")):
            return href
    return ""


def extract_contacts(
    *,
    url: str,
    markdown: str = "",
    html: str = "",
    links: Any = None,
    title: str = "",
    intent: str = "",
    native_emails: Any = None,
    native_phones: Any = None,
) -> list[dict[str, str]]:
    """Collect public name, phone, email, and contact-form details from a page."""
    blob = f"{title}\n{markdown}\n{html}"
    emails = extract_emails(blob)
    phones = extract_phones(blob)
    collected = collect_page_contacts(
        title=title, markdown=markdown, html=html,
        native_emails=native_emails, native_phones=native_phones,
    )
    for email in collected["emails"]:
        if email not in emails:
            emails.append(email)
    for phone in collected["phones"]:
        if re.sub(r"\D", "", phone) not in {re.sub(r"\D", "", item) for item in phones}:
            phones.append(phone)
    name = extract_contact_name(markdown, title)
    form = extract_contact_form(url, markdown, html, links)
    if intent and not _matches_intent(f"{name} {title} {blob}", intent):
        emails = [item for item in emails if intent.lower() in item]
        phones = [item for item in phones if intent.lower() in item]
        if not emails and not phones and intent.lower() not in (form or "").lower():
            return []
    records: list[dict[str, str]] = []
    if emails or phones or form or name:
        detail_bits = [bit for bit in (name, emails[0] if emails else "", phones[0] if phones else "", "contact form" if form else "") if bit]
        records.append(
            {
                "url": form or (f"mailto:{emails[0]}" if emails else url),
                "title": name or (emails[0] if emails else title or "Contact"),
                "name": name,
                "email": ", ".join(emails),
                "phone": ", ".join(phones),
                "form": form,
                "detail": " · ".join(detail_bits),
                "source": "contact",
            }
        )
    return records


def extract_videos(
    *,
    markdown: str = "",
    links: Any = None,
    base_url: str = "",
    intent: str = "",
) -> list[dict[str, str]]:
    found: dict[str, dict[str, str]] = {}

    def add(href: str, title: str = "") -> None:
        if not href:
            return
        if href.startswith("/") and base_url:
            href = urljoin(base_url, href)
        if not href.startswith("http"):
            return
        lowered = href.lower()
        if not any(bit in lowered for bit in VIDEO_HOST_BITS) and not any(lowered.split("?", 1)[0].endswith(bit) for bit in VIDEO_FILE_BITS):
            return
        clean = normalize_url(href)
        label = title or clean
        if intent and not _matches_intent(f"{label} {clean}", intent):
            return
        found[clean] = {"url": clean, "title": label, "source": "video"}

    for title, href in MARKDOWN_LINK.findall(markdown or ""):
        add(href, title)
    for href in flatten_links(links):
        add(href)
    return list(found.values())


def extract_linkedin(
    *,
    markdown: str = "",
    html: str = "",
    links: Any = None,
    intent: str = "",
) -> list[dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    blob = f"{markdown}\n{html}"

    def add(href: str, title: str = "") -> None:
        if not href:
            return
        match = LINKEDIN_RE.search(href)
        if not match:
            return
        clean = normalize_url(match.group(0).rstrip(".,);"))
        label = title or clean
        if intent and not _matches_intent(f"{label} {clean} {blob}", intent):
            return
        found[clean] = {"url": clean, "title": label, "source": "linkedin"}

    for title, href in MARKDOWN_LINK.findall(markdown or ""):
        add(href, title)
    for href in flatten_links(links):
        add(href)
    for href in LINKEDIN_RE.findall(blob):
        add(href)
    return list(found.values())


def listing_id(url: str) -> str:
    parsed = urlparse(url)
    query = {key.lower(): values for key, values in parse_qs(parsed.query).items()}
    # Prefer a query identifier over the last path segment: assessor pages
    # (PropertyQuery.aspx?STRAP=...) would otherwise all share one id and
    # collapse in the index.
    for key in ("casenumber", "strap", "parcel", "parcelid", "propertyid", "bidid", "key", "folio", "id"):
        values = query.get(key)
        if values and values[0]:
            return values[0]
    path = parsed.path.rstrip("/")
    return path.rsplit("/", 1)[-1] if path else url


def useful_title(title: str) -> str:
    text = unescape(re.sub(r"<[^>]+>", " ", title or ""))
    text = re.sub(r"\s+", " ", text).strip(" \t-–—|:•")
    text = re.sub(r"[→←↓↑»›]+", "", text).strip()
    if not text or text.lower().startswith("http"):
        return ""
    if not re.match(r"[A-Za-z0-9]", text):
        return ""
    if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", text.lower()):
        return ""
    lowered = text.lower()
    if lowered in SKIP_TITLES or lowered in {"log in", "login"}:
        return ""
    if lowered.startswith(("browse ", "learn more", "read more", "click here", "explore ")):
        return ""
    if any(lowered.startswith(prefix) for prefix in WEAK_TITLE_PREFIXES):
        stripped = CTA_PREFIX.sub("", text)
        stripped = CTA_SUFFIX.sub("", stripped).strip()
        if (
            stripped
            and stripped.lower() not in SKIP_TITLES
            and stripped.lower() not in {"service", "more", "started"}
            and not any(stripped.lower().startswith(prefix) for prefix in WEAK_TITLE_PREFIXES)
        ):
            return stripped
        return ""
    return text


def better_title(current: str, incoming: str, url: str = "") -> bool:
    new = useful_title(incoming)
    if not new:
        return False
    old = useful_title(current)
    if not old:
        return True
    if old.lower() == new.lower():
        return False
    slug = humanize_slug(url) if url else ""
    if slug and old.lower() == slug.lower():
        return True
    old_cta = useful_title(current).lower() != re.sub(r"\s+", " ", current).strip().lower() or any(
        current.lower().strip().startswith(prefix) for prefix in WEAK_TITLE_PREFIXES
    )
    new_cta = any(incoming.lower().strip().startswith(prefix) for prefix in WEAK_TITLE_PREFIXES)
    if old_cta and not new_cta:
        return True
    if new_cta and not old_cta:
        return False
    return len(new) > len(old)


def humanize_slug(url: str) -> str:
    slug = listing_id(url)
    # Zillow-style URLs end in a bare id (2054304154_zpid); the address slug
    # lives in the previous segment.
    segments = [part for part in urlparse(url).path.rstrip("/").split("/") if part]
    if len(segments) > 1 and re.fullmatch(r"[0-9]+(_[a-z0-9]+)?", slug, re.I):
        slug = segments[-2]
    slug = re.sub(r"[-_]+", " ", slug)
    slug = re.sub(r"\s+", " ", slug).strip()
    if not slug or slug.lower().startswith("http"):
        return ""
    words = []
    for word in slug.split(" "):
        if word.lower() in {"ai", "sdr", "rag", "pdf", "ux", "api", "crm", "seo", "usa", "uk"}:
            words.append(word.upper())
        elif word.isdigit():
            words.append(word)
        else:
            words.append(word[:1].upper() + word[1:])
    return " ".join(words)


def normalize_title_text(title: str) -> str:
    text = unescape(re.sub(r"<[^>]+>", " ", title or ""))
    return re.sub(r"\s+", " ", text).strip()


def is_cta_title(title: str) -> bool:
    text = normalize_title_text(title)
    if not text:
        return False
    return not bool(useful_title(text))


def document_title(
    *,
    html: str = "",
    metadata: dict[str, Any] | None = None,
    fallback: str = "",
) -> str:
    """Prefer the HTML <title> tag, then metadata / og:title. Keep the full string."""
    meta = metadata or {}
    html_title = ""
    match = TITLE_TAG.search(html or "")
    if match:
        html_title = normalize_title_text(match.group(1))
    og = ""
    og_match = OG_TITLE.search(html or "") or OG_TITLE_REV.search(html or "")
    if og_match:
        og = normalize_title_text(og_match.group(1))
    candidates = (
        html_title,
        normalize_title_text(str(meta.get("title") or "")),
        normalize_title_text(str(meta.get("ogTitle") or meta.get("og_title") or "")),
        og,
        normalize_title_text(fallback),
    )
    for text in candidates:
        if not text or text.lower().startswith("http"):
            continue
        if is_cta_title(text):
            continue
        return text
    return ""


def clean_page_title(title: str) -> str:
    return document_title(fallback=title)


def _plain(value: str) -> str:
    text = unescape(re.sub(r"<[^>]+>", " ", value or ""))
    return re.sub(r"\s+", " ", text).strip()


def fields_from_text(text: str) -> dict[str, str]:
    blob = text or ""
    fields: dict[str, str] = {}
    price = PRICE_RE.search(blob)
    if price:
        fields["price"] = re.sub(r"\s+", " ", price.group(0)).strip()
    beds = BEDS_RE.search(blob)
    if beds:
        fields["beds"] = beds.group(1)
    baths = BATHS_RE.search(blob)
    if baths:
        fields["baths"] = baths.group(1)
    sqft = SQFT_RE.search(blob)
    if sqft:
        fields["sqft"] = sqft.group(1)
    location = LOCATION_RE.search(blob)
    if location:
        fields["location"] = location.group(1).strip()
    date = DATE_RE.search(blob)
    if date:
        fields["date"] = date.group(0)
    case = CASE_NUMBER.search(blob)
    if case:
        fields["case_number"] = case.group(1)
    for line in blob.splitlines():
        clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line).strip()
        match = LABEL_LINE.match(clean)
        if not match:
            continue
        label = re.sub(r"\s+", " ", match.group(1)).strip().lower()
        value = match.group(2).strip()
        key = LABEL_ALIASES.get(label)
        if key and value and key not in fields:
            fields[key] = value
    return fields


def merge_listing_fields(target: dict[str, str], incoming: dict[str, str]) -> None:
    incoming_title = normalize_title_text(incoming.get("title") or "")
    page_title = incoming.get("title_kind") == "page" and incoming_title and not is_cta_title(incoming_title)
    if page_title:
        # A detail page's own title wins, unless it is a generic portal name
        # ("Online Parcel Inquiry") and the existing title is specific
        # (a parcel number or street address).
        existing = target.get("title") or ""
        if not existing or any(ch.isdigit() for ch in incoming_title) or not any(ch.isdigit() for ch in existing):
            target["title"] = incoming_title
            target["title_kind"] = "page"
    elif target.get("title_kind") != "page" and better_title(
        target.get("title") or "", incoming_title, target.get("url") or ""
    ):
        target["title"] = useful_title(incoming_title) or incoming_title
    for key, value in incoming.items():
        if key in {"url", "source", "title", "title_kind"}:
            continue
        text = str(value or "").strip()
        current = str(target.get(key) or "").strip()
        if page_title and key in {"price", "location", "beds", "baths", "sqft", "date", "status", "image"}:
            # Detail pages are authoritative for their own fields: a price
            # scraped from a shared table window must not block the real one.
            if text:
                target[key] = text
            continue
        if key == "description" and text:
            weak = (
                not current
                or current.lower() in SKIP_TITLES
                or current.lower() == str(target.get("title") or "").lower()
                or current.lower().startswith(("get ", "explore ", "learn more", "visit "))
            )
            incoming_weak = text.lower() in SKIP_TITLES or text.lower().startswith(
                ("get ", "explore ", "learn more", "visit ")
            )
            if weak and not incoming_weak:
                target[key] = text
            continue
        if text and not current:
            target[key] = text


class _AnchorCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[dict[str, str]] = []
        self._skip = 0
        self._nav_depth = 0
        self._card: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skip += 1
            return
        if self._skip:
            return
        attr = {key: value or "" for key, value in attrs}
        if tag in {"header", "nav", "footer"}:
            self._nav_depth += 1
        if tag == "a" and attr.get("href"):
            self._card = {
                "href": attr["href"],
                "text": [],
                "heading": [],
                "paras": [],
                "img": "",
                "in_heading": False,
                "in_p": False,
                "in_nav": self._nav_depth > 0,
            }
        if self._card is None:
            return
        if tag == "img" and attr.get("src") and not self._card["img"]:
            self._card["img"] = attr["src"]
        if tag in {"h1", "h2", "h3", "h4", "strong"}:
            self._card["in_heading"] = True
        if tag == "p":
            self._card["in_p"] = True

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip:
            self._skip -= 1
            return
        if tag in {"header", "nav", "footer"}:
            self._nav_depth = max(0, self._nav_depth - 1)
        if self._card is None:
            return
        if tag in {"h1", "h2", "h3", "h4", "strong"}:
            self._card["in_heading"] = False
        if tag == "p":
            self._card["in_p"] = False
        if tag == "a":
            self.cards.append(self._card)
            self._card = None

    def handle_data(self, data: str) -> None:
        if self._skip or self._card is None:
            return
        self._card["text"].append(data)
        if self._card.get("in_heading"):
            self._card["heading"].append(data)
        if self._card.get("in_p"):
            self._card["paras"].append(data)


def extract_markdown_cards(markdown: str, base_url: str = "") -> list[dict[str, str]]:
    if not markdown:
        return []
    lines = markdown.splitlines()
    found: list[dict[str, str]] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        match = HEADING_LINE.match(stripped)
        if not match or stripped.startswith("# "):
            continue
        title = useful_title(match.group(1))
        if not title:
            continue
        window = lines[index + 1 : index + 9]
        blob = "\n".join(window)
        href = ""
        for _text, link in MARKDOWN_LINK.findall(blob):
            candidate = link
            if candidate.startswith("/") and base_url:
                candidate = urljoin(base_url, candidate)
            if candidate.startswith("http"):
                href = candidate
                break
        if not href:
            continue
        description = ""
        for item in window:
            clean = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", item)
            clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean).strip()
            if len(clean) < 24 or clean.lower() in SKIP_TITLES:
                continue
            description = clean[:240]
            break
        record = {
            "url": normalize_url(href),
            "title": title,
            "description": description,
            "source": "card",
        }
        record.update(fields_from_text(f"{title}\n{blob}"))
        found.append(record)
    return found


def extract_html_cards(html: str, base_url: str = "") -> list[dict[str, str]]:
    if not html:
        return []
    parser = _AnchorCollector()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return []
    page = normalize_url(base_url) if base_url else ""
    found: list[dict[str, str]] = []
    for card in parser.cards:
        if card.get("in_nav"):
            continue  # header/nav/footer links are not listing cards
        href = str(card.get("href") or "").strip()
        if href.startswith("/") and base_url:
            href = urljoin(base_url, href)
        if not href.startswith("http"):
            continue
        url = normalize_url(href)
        if page and url == page:
            continue
        heading = useful_title(" ".join(card.get("heading") or []))
        link_text = useful_title(" ".join(card.get("text") or []))
        paras = [_plain(item) for item in (card.get("paras") or []) if _plain(item)]
        description = next((item for item in paras if item.lower() not in SKIP_TITLES), "")
        if not description:
            leftover = _plain(" ".join(card.get("text") or []))
            if heading and leftover.lower().startswith(heading.lower()):
                leftover = leftover[len(heading) :].strip(" -–—|")
            if leftover and useful_title(leftover) and leftover.lower() not in SKIP_TITLES and leftover != heading:
                description = leftover[:240]
        if description and (description.lower() in SKIP_TITLES or not useful_title(description) and description.lower().startswith(("get ", "explore ", "learn more"))):
            description = ""
        title = heading or link_text
        record = {"url": url, "title": title, "description": description, "source": "html"}
        image = str(card.get("img") or "")
        if image.startswith("/") and base_url:
            image = urljoin(base_url, image)
        if image.startswith("http") and _usable_image(image):
            record["image"] = image
        record.update(fields_from_text(f"{title}\n{description}\n{_plain(' '.join(card.get('text') or []))}"))
        found.append(record)
    return found


def markdown_context(markdown: str, url: str) -> dict[str, str]:
    if not markdown or not url:
        return {}
    needle = normalize_url(url)
    lines = markdown.splitlines()
    hit = -1
    for index, line in enumerate(lines):
        if needle in line or needle.replace("https://", "http://") in line:
            hit = index
            break
        path = urlparse(needle).path
        if path and path != "/" and path in line:
            hit = index
            break
    if hit < 0:
        return {}
    window = lines[max(0, hit - 10) : hit + 3]
    heading = ""
    description = ""
    for line in reversed(window[: min(len(window), 11)]):
        stripped = line.strip()
        match = HEADING_LINE.match(stripped)
        if not match or stripped.startswith("# "):
            continue
        if useful_title(match.group(1)):
            heading = useful_title(match.group(1))
            break
    texts: list[str] = []
    for line in window:
        clean = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", line)
        clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean).strip()
        if not clean or HEADING_LINE.match(line.strip()) or clean.lower() in SKIP_TITLES:
            continue
        if useful_title(clean) == "" and clean.lower().startswith("learn more"):
            continue
        if clean.startswith("#"):
            continue
        texts.append(clean)
    if heading:
        after = False
        collected: list[str] = []
        for line in window:
            match = HEADING_LINE.match(line.strip())
            if match and useful_title(match.group(1)) == heading:
                after = True
                continue
            if after:
                clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line).strip()
                if clean and not clean.lower().startswith("learn more") and not MARKDOWN_IMAGE.search(line):
                    collected.append(clean)
        if collected:
            description = collected[0][:240]
            if len(collected) > 1 and len(description) < 40:
                description = f"{description} {collected[1]}"[:240]
    elif texts:
        description = texts[0][:240]
    blob = "\n".join(window)
    record = {"title": heading, "description": description}
    record.update(fields_from_text(blob))
    for href in MARKDOWN_IMAGE.findall(blob):
        if _usable_image(href):
            record["image"] = href
            break
    return record


def first_paragraph(markdown: str) -> str:
    for line in (markdown or "").splitlines():
        clean = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", line)
        clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", clean).strip()
        clean = re.sub(r"^#+\s*", "", clean).strip()
        if len(clean) < 40:
            continue
        if clean.lower() in SKIP_TITLES:
            continue
        return clean[:240]
    return ""


def listing_from_page(
    *,
    url: str,
    title: str = "",
    markdown: str = "",
    html: str = "",
    raw_html: str = "",
    metadata: dict[str, Any] | None = None,
) -> dict[str, str]:
    meta = metadata or {}
    page_title = document_title(html=html, metadata=meta, fallback=title)
    description = str(meta.get("description") or meta.get("og_description") or "").strip()
    if not description or re.search(r"[a-z][A-Z]", description):
        description = first_paragraph(markdown) or description
    record = {
        "url": url,
        "title": page_title,
        "description": description[:240],
        "source": "page",
        "title_kind": "page" if page_title else "",
    }
    image = extract_listing_image(markdown=markdown, html=html, metadata=meta, base_url=url)
    if image:
        record["image"] = image
    record.update(fields_from_text(f"{page_title}\n{description}\n{markdown or ''}"))
    # Structured data beats regex — including overriding a stray first-match
    # from the text scan (a "$49" promo beating the real list price).
    # Titles and descriptions keep the page version.
    for key, value in json_ld_fields(raw_html or html or "", url).items():
        if key not in {"title", "description"} and value:
            record[key] = value
    # Embedded app state (Next.js etc.) is the other structured source.
    for key, value in embedded_state_fields(raw_html or html or "", url).items():
        if key not in {"title", "description"} and value:
            record[key] = value
    return record


def html_context(html: str, url: str, base_url: str = "") -> dict[str, str]:
    if not html or not url:
        return {}
    needle = normalize_url(url)
    path = urlparse(needle).path
    index = html.find(needle)
    if index < 0 and needle.startswith("https://"):
        index = html.find("http://" + needle[len("https://") :])
    if index < 0 and path and path != "/":
        index = html.find(path)
    if index < 0:
        return {}
    before = html[max(0, index - 1800) : index]
    after = html[index : index + 900]
    close = after.lower().find("</a>")
    inner = after[:close] if close != -1 else ""
    heading = ""
    description = ""
    inner_headings = [_plain(item) for item in re.findall(r"<h[2-4]\b[^>]*>(.*?)</h[2-4]>", inner, re.I | re.S)]
    inner_paras = [_plain(item) for item in re.findall(r"<p\b[^>]*>(.*?)</p>", inner, re.I | re.S)]
    if inner_headings:
        heading = next((useful_title(item) for item in inner_headings if useful_title(item)), "")
        description = next((item[:240] for item in inner_paras if item and item != heading), "")
    if not heading:
        before_headings = [_plain(item) for item in re.findall(r"<h[2-4]\b[^>]*>(.*?)</h[2-4]>", before, re.I | re.S)]
        heading = next((useful_title(item) for item in reversed(before_headings) if useful_title(item)), "")
        before_paras = [_plain(item) for item in re.findall(r"<p\b[^>]*>(.*?)</p>", before, re.I | re.S)]
        description = next(
            (
                item[:240]
                for item in reversed(before_paras)
                if item
                and item.lower() not in SKIP_TITLES
                and not item.lower().startswith(("get ", "explore ", "learn more"))
                and item != heading
            ),
            "",
        )
    record = {"title": heading, "description": description}
    record.update(fields_from_text(f"{heading}\n{description}"))
    window = before[-800:] + after[:400]
    image_match = re.search(r'<img\b[^>]+(?:src|data-src)=["\']([^"\']+)["\']', window, re.I)
    if image_match:
        image = image_match.group(1)
        if image.startswith("/") and base_url:
            image = urljoin(base_url, image)
        if image.startswith("http") and _usable_image(image):
            record["image"] = image
    return record


def enrich_listings(
    listings: list[dict[str, str]],
    *,
    markdown: str = "",
    html: str = "",
    page_url: str = "",
) -> None:
    cards = {normalize_url(item["url"]): item for item in extract_html_cards(html, page_url)}
    page = normalize_url(page_url) if page_url else ""
    for item in listings:
        url = normalize_url(item.get("url") or "")
        if url in cards:
            merge_listing_fields(item, cards[url])
        # Already well-described items skip the window scans: on a big
        # results page these run per listing and dominate extraction time.
        if item.get("description") and (item.get("price") or item.get("location") or item.get("sqft")):
            continue
        html_fields = html_context(html, url, page_url)
        if html_fields:
            merge_listing_fields(item, html_fields)
        context = markdown_context(markdown, url)
        if context:
            merge_listing_fields(item, context)
        if item.get("description") and (
            item["description"].lower() in SKIP_TITLES
            or item["description"].lower() == str(item.get("title") or "").lower()
            or item["description"].lower().startswith(("get ", "explore ", "learn more"))
        ):
            item["description"] = (context or {}).get("description") or (html_fields or {}).get("description") or ""
        if page and url == page:
            page_fields = listing_from_page(url=url, markdown=markdown, html=html)
            merge_listing_fields(item, page_fields)
        if item.get("title_kind") == "page" and item.get("title") and not is_cta_title(item["title"]):
            item["title"] = normalize_title_text(item["title"])
        elif not useful_title(item.get("title") or "") or is_cta_title(item.get("title") or ""):
            item["title"] = humanize_slug(url)
        else:
            item["title"] = useful_title(item.get("title") or "") or humanize_slug(url)
        if not item.get("description"):
            item["description"] = ""


def align_listing_fields(listings: list[dict[str, str]]) -> list[dict[str, str]]:
    extra: list[str] = []
    seen = set(STANDARD_LISTING_FIELDS) | {"url", "source", "id", "kind", "detail", "title_kind"}
    for item in listings:
        for key, value in item.items():
            if key in seen or not str(value or "").strip():
                continue
            extra.append(key)
            seen.add(key)
    keys = list(STANDARD_LISTING_FIELDS) + extra
    for item in listings:
        if item.get("title_kind") == "page" and item.get("title") and not is_cta_title(item["title"]):
            item["title"] = normalize_title_text(item["title"])
        elif not useful_title(item.get("title") or "") or is_cta_title(item.get("title") or ""):
            item["title"] = humanize_slug(item.get("url") or "")
        for key in keys:
            item.setdefault(key, "")
    return listings
