import tempfile
import unittest
from pathlib import Path

import crawler.store as store
from crawler import index

def _isolated_root():
    root = Path(tempfile.mkdtemp())
    store.project_root = lambda: root  # noqa: E731
    index.project_root = lambda: root  # noqa: E731
    return root


def payload(**listing):
    base = {
        "id": "site-1", "kind": "real-estate", "name": "Site",
        "ok": True, "listing_count": 1, "page_count": 1, "errors": [],
        "listings": [listing],
    }
    return base


class IndexTests(unittest.TestCase):
    def setUp(self):
        _isolated_root()

    def test_upsert_never_degrades_fields(self):
        good = {"id": "L1", "url": "https://ex.test/listing/1", "title": "Home",
                "price": "450000", "sqft": "1800", "beds": "3"}
        poor = {"id": "L1", "url": "https://ex.test/listing/1", "title": "Home",
                "price": "", "sqft": "", "beds": ""}
        index.index_run_payload("20261226T000000000000Z", payload(**good), "a.json")
        index.index_run_payload("20261226T010000000000Z", payload(**poor), "b.json")
        rows = index.query_listings(site="site-1")["items"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["price"], "450000")
        self.assertEqual(rows[0]["sqft"], "1800")
        self.assertEqual(rows[0]["beds"], "3")
        self.assertEqual(rows[0]["first_seen"], "2026-12-26T00:00:00+00:00")
        self.assertEqual(rows[0]["last_seen"], "2026-12-26T01:00:00+00:00")

    def test_query_and_stats(self):
        index.index_run_payload(
            "20261226T020000000000Z",
            payload(id="L2", url="https://ex.test/listing/2", title="Denver Loft",
                    location="Denver, CO 80202"),
            "c.json")
        self.assertEqual(index.query_listings(q="Denver")["total"], 1)
        self.assertEqual(index.query_listings(site="other")["total"], 0)
        stats = index.stats()
        self.assertEqual(stats["listings"], 1)
        self.assertEqual(stats["unsynced"], 1)


if __name__ == "__main__":
    unittest.main()
