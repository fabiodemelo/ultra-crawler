import gzip
import unittest
from unittest.mock import patch

import httpx

from crawler import listings
from crawler.client import looks_engine_down


START = "https://example.test/search?page=1"


class PathFilterTests(unittest.TestCase):
    def test_include_and_exclude(self):
        source = {"scope": "listings", "include_paths": ["/listing/", "/search"],
                  "exclude_paths": ["/listing/secret"]}
        self.assertTrue(listings._keep_url("https://example.test/listing/1", START, "listings", source))
        self.assertTrue(listings._keep_url("https://example.test/search?page=2", START, "listings", source))
        self.assertFalse(listings._keep_url("https://example.test/about", START, "listings", source))
        self.assertFalse(listings._keep_url("https://example.test/listing/secret", START, "listings", source))

    def test_no_filter_keeps_same_host(self):
        self.assertTrue(listings._keep_url("https://example.test/anything", START, "site", {}))
        self.assertTrue(listings._keep_url("https://example.test/anything", START, "site", None))

    def test_regex_include(self):
        source = {"include_paths": [r"^/listing/\d+$"], "exclude_paths": []}
        self.assertTrue(listings._path_allowed("https://example.test/listing/42", source))
        self.assertFalse(listings._path_allowed("https://example.test/listing/abc", source))


class NextPageTests(unittest.TestCase):
    def test_rel_next_and_query_increments(self):
        doc = {"html": '<a rel="next" href="/search?page=2">Next</a>',
               "markdown": ""}
        found = listings.find_next_pages(doc, START)
        self.assertEqual(found[0], "https://example.test/search?page=2")
        self.assertIn("https://example.test/search?page=3", found)

    def test_markdown_next_link(self):
        doc = {"html": "", "markdown": "[Next](https://example.test/search?page=2)"}
        self.assertEqual(listings.find_next_pages(doc, START, limit=1),
                         ["https://example.test/search?page=2"])

    def test_no_pagination(self):
        self.assertEqual(listings.find_next_pages({"html": "", "markdown": "hi"}, "https://example.test/"), [])


class EngineDownTests(unittest.TestCase):
    def test_connection_refused(self):
        self.assertTrue(looks_engine_down(
            "HTTPConnectionPool(host='127.0.0.1', port=3002): Max retries exceeded with url: "
            "/v2/scrape (Caused by NewConnectionError: [Errno 61] Connection refused)"))

    def test_page_errors_are_not_engine_down(self):
        self.assertFalse(looks_engine_down("HTTP 403 on https://example.test/x"))
        self.assertFalse(looks_engine_down("Navigation timed out"))
        self.assertFalse(looks_engine_down("Bot check blocked https://example.test/x"))


class SitemapTests(unittest.TestCase):
    def test_gzip_body_decompressed(self):
        xml = '<urlset><url><loc>https://ex.test/a</loc></url></urlset>'
        gz = gzip.compress(xml.encode())

        class Resp:
            content = gz

            def raise_for_status(self):
                pass

        with patch.object(listings.httpx, "get", return_value=Resp()):
            self.assertEqual(listings._plain_get("https://ex.test/sitemap.xml.gz"), xml)

    def test_fetch_bodies_parallel_preserves_order(self):
        bodies = {
            "https://ex.test/1.xml": "<urlset><url><loc>https://ex.test/a</loc></url></urlset>",
            "https://ex.test/2.xml": "<urlset><url><loc>https://ex.test/b</loc></url></urlset>",
        }

        class Resp:
            def __init__(self, content):
                self.content = content.encode()

            def raise_for_status(self):
                pass

        def fake_get(url, **kwargs):
            return Resp(bodies[url])

        with patch.object(listings.httpx, "get", side_effect=fake_get):
            result = listings._fetch_sitemap_bodies(list(bodies))
        self.assertEqual(len(result), 2)
        self.assertIn("https://ex.test/a", result[0])
        self.assertIn("https://ex.test/b", result[1])


if __name__ == "__main__":
    unittest.main()
