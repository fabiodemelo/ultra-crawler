import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

import crawler.store as store
from crawler import listings

_TMP_ROOT = Path(tempfile.mkdtemp())
store.project_root = lambda: _TMP_ROOT  # noqa: E731

START = "https://example.test/search?page=1"
DETAIL_LD = (
    '<script type="application/ld+json">'
    '{"@type":"RealEstateListing","name":"{name}","url":"{url}",'
    '"address":{"@type":"PostalAddress","streetAddress":"123 Main St",'
    '"addressLocality":"Springfield","addressRegion":"IL","postalCode":"62701"},'
    '"offers":{"@type":"Offer","price":450000},'
    '"numberOfBedrooms":3,"numberOfBathroomsTotal":2,'
    '"floorSize":{"@type":"QuantitativeValue","value":1800,"unitText":"SquareFoot"}}'
    "</script>"
)


def detail_doc(url):
    name = url.rsplit("/", 1)[-1]
    return {
        "markdown": f"# {name} 123 Main St\n3 bd 2 ba",
        "html": DETAIL_LD.replace("{name}", name).replace("{url}", url),
        "links": [], "images": [],
        "metadata": {"title": f"{name} 123 Main St", "status_code": 200},
    }


class FakeClient:
    def __init__(self, pages=None):
        self.pages = pages or {}
        self.map_calls = []
        self.scrape_formats = []

    def map(self, url, limit):
        self.map_calls.append(limit)
        return SimpleNamespace(links=[
            "https://example.test/listing/1",
            "https://example.test/listing/2",
            "https://example.test/about",
        ])

    def scrape(self, url, **kwargs):
        self.scrape_formats.append(list(kwargs.get("formats") or []))
        if url in self.pages:
            return self.pages[url]
        if url == START:
            return {"markdown": "[Home 1](https://example.test/listing/1)\n[Next](https://example.test/search?page=2)",
                    "html": "", "links": [], "images": [],
                    "metadata": {"title": "Results", "status_code": 200}}
        if url == "https://example.test/search?page=2":
            return {"markdown": "[Home 3](https://example.test/listing/3)", "html": "", "links": [],
                    "images": [], "metadata": {"title": "Results 2", "status_code": 200}}
        if url == "https://example.test/search?page=3":
            return {"markdown": "no more results", "html": "", "links": [],
                    "images": [], "metadata": {"title": "Results 3", "status_code": 200}}
        return detail_doc(url)


def make_source(**overrides):
    source = {
        "id": "test", "name": "Test", "kind": "real-estate", "kinds": ["real-estate"],
        "url": START, "crawl_url": START, "scope": "listings", "pause_seconds": 0,
        "listing_patterns": ["/listing/"], "include_paths": ["/listing/", "/search"],
        "exclude_paths": [],
    }
    source.update(overrides)
    return source


DEFAULTS = {"scrape_formats": ["markdown", "links"], "timeout_ms": 10000}


class _VirtualClock:
    """time module stand-in: sleep() advances the clock instead of waiting."""

    def __init__(self):
        self.now = 1_000_000.0

    def time(self):
        return self.now

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += float(seconds)


class HarvestTests(unittest.TestCase):
    def setUp(self):
        # scrape_page tries plain HTTP first for listings scope; the fake
        # client stands in for the engine, so keep plain fetches offline.
        patcher = patch.object(listings, "_plain_doc", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)
        # Sitemap rescue also does real HTTP; stub it out for the fake sites.
        patcher = patch.object(listings, "sitemap_urls", return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)
        # Backoff/cooldown waits become instant under a virtual clock.
        patcher = patch.object(listings, "time", _VirtualClock())
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_map_budget_independent_and_json_ld(self):
        client = FakeClient()
        result = listings.harvest_source(
            client, make_source(), DEFAULTS, 10000, 10, 40,
            options={"pause_seconds": 0, "bypass": False})
        self.assertEqual(client.map_calls, [40])
        by_url = {r["url"]: r for r in result["listings"]}
        detail = by_url["https://example.test/listing/1"]
        self.assertEqual(detail["price"], "450000")
        self.assertEqual(detail["sqft"], "1800")
        self.assertIn("Springfield", detail["location"])
        self.assertNotIn("https://example.test/about", by_url)
        self.assertIn("https://example.test/listing/3", by_url)
        self.assertIn("rawHtml", client.scrape_formats[0])
        self.assertIn("images", client.scrape_formats[0])

    def test_crawled_writes_batched(self):
        result = listings.harvest_source(
            FakeClient(), make_source(), DEFAULTS, 10000, 10, 40,
            options={"pause_seconds": 0, "bypass": False})
        crawled = json.loads((_TMP_ROOT / "data" / "crawled.json").read_text())["urls"]
        self.assertIn("example.test/listing/1", crawled)
        self.assertIn("example.test/search?page=2", crawled)
        self.assertNotIn("example.test/about", crawled)

    def test_engine_down_recycles_and_retries(self):
        class FlakyClient(FakeClient):
            def __init__(self):
                super().__init__()
                self.failed_once = False

            def scrape(self, url, **kwargs):
                if url == START and not self.failed_once:
                    self.failed_once = True
                    raise RuntimeError(
                        "HTTPConnectionPool(host='127.0.0.1', port=3002): Max retries exceeded "
                        "with url: /v2/scrape (Caused by NewConnectionError: Connection refused)")
                return super().scrape(url, **kwargs)

        client = FlakyClient()
        with patch.object(listings, "restart_local_engine", return_value=True) as restart:
            result = listings.harvest_source(
                client, make_source(), DEFAULTS, 10000, 3, 10,
                options={"pause_seconds": 0, "bypass": False})
        self.assertTrue(restart.called)
        self.assertTrue(result["listings"])
        # Start page + 2 frontiers (phase 1) + 3 detail pages (phase 2).
        self.assertEqual(result["page_count"], 6)
        self.assertEqual(result["detail_count"], 3)

    def test_phase2_enriches_external_original(self):
        # A county index links to the auction site's detail page on another
        # domain. Phase 2 must follow it even though it matches no pattern.
        class CountyClient(FakeClient):
            def scrape(self, url, **kwargs):
                self.scrape_formats.append(list(kwargs.get("formats") or []))
                if url == START:
                    return {"markdown": "[County Parcel 9](https://other.test/detail/9)",
                            "html": "", "links": [], "images": [],
                            "metadata": {"title": "Parcels", "status_code": 200}}
                if url == "https://other.test/detail/9":
                    return {"markdown": "![](https://ex.test/photo9.jpg)\nPrice: $12,500\n3 bd 2 ba",
                            "html": "", "links": [], "images": [],
                            "metadata": {"title": "Parcel 9", "status_code": 200}}
                return super().scrape(url, **kwargs)

        result = listings.harvest_source(
            CountyClient(), make_source(), DEFAULTS, 10000, 2, 10,
            options={"pause_seconds": 0, "bypass": False, "detail_limit": 5})
        by_url = {r["url"]: r for r in result["listings"]}
        external = by_url.get("https://other.test/detail/9")
        self.assertIsNotNone(external, result["listings"])
        self.assertEqual(external.get("image"), "https://ex.test/photo9.jpg")
        self.assertIn("12,500", external.get("price", ""))
        self.assertGreaterEqual(result["detail_count"], 1)

    def test_phase2_skips_complete_listings(self):
        class CompleteClient(FakeClient):
            def __init__(self):
                super().__init__()
                self.calls = {}

            def scrape(self, url, **kwargs):
                self.calls[url] = self.calls.get(url, 0) + 1
                self.scrape_formats.append(list(kwargs.get("formats") or []))
                if url == START:
                    return {"markdown": "",
                            "html": ('<a href="https://example.test/listing/1">'
                                     '<img src="https://ex.test/p1.jpg">'
                                     '<h2>Home One</h2><p>$99,000 3 bd</p></a>'),
                            "links": [], "images": [],
                            "metadata": {"title": "Results", "status_code": 200}}
                return super().scrape(url, **kwargs)

        client = CompleteClient()
        result = listings.harvest_source(
            client, make_source(), DEFAULTS, 10000, 2, 10,
            options={"pause_seconds": 0, "bypass": False, "detail_limit": 5})
        listing = next((r for r in result["listings"] if r["url"].endswith("/listing/1")), None)
        self.assertIsNotNone(listing)
        self.assertEqual(listing.get("image"), "https://ex.test/p1.jpg")
        # Image + price already present: phase 2 must not re-scrape it,
        # while the incomplete map/frontier listings still enrich.
        self.assertEqual(client.calls.get("https://example.test/listing/1", 0), 0)
        self.assertEqual(result["detail_count"], 2)

    def test_timeout_retries_are_per_page(self):
        class TimeoutClient(FakeClient):
            def __init__(self):
                super().__init__()
                self.calls = {}

            def scrape(self, url, **kwargs):
                self.calls[url] = self.calls.get(url, 0) + 1
                if url.startswith("https://example.test/listing/") and self.calls[url] < 3:
                    raise RuntimeError("Navigation timed out")
                return super().scrape(url, **kwargs)

        client = TimeoutClient()
        result = listings.harvest_source(
            client, make_source(), DEFAULTS, 10000, 3, 10,
            options={"pause_seconds": 0, "bypass": False})
        # Each detail page failed twice then succeeded on its own budget.
        self.assertEqual(client.calls["https://example.test/listing/1"], 3)
        self.assertEqual(client.calls["https://example.test/listing/2"], 3)
        self.assertGreaterEqual(result["listing_count"], 2)


if __name__ == "__main__":
    unittest.main()
