import json
import unittest

from crawler import extract


def ld_html(node):
    return f'<script type="application/ld+json">{json.dumps(node)}</script>'


class JsonLdTests(unittest.TestCase):
    def test_real_estate_listing(self):
        node = {
            "@type": "RealEstateListing",
            "name": "123 Main St",
            "url": "https://ex.test/listing/1",
            "address": {
                "@type": "PostalAddress",
                "streetAddress": "123 Main St",
                "addressLocality": "Springfield",
                "addressRegion": "IL",
                "postalCode": "62701",
            },
            "offers": {"@type": "Offer", "price": 450000, "availability": "https://schema.org/InStock"},
            "numberOfBedrooms": 3,
            "numberOfBathroomsTotal": 2,
            "floorSize": {"@type": "QuantitativeValue", "value": 1800, "unitText": "SquareFoot"},
        }
        fields = extract.json_ld_fields(ld_html(node), "https://ex.test/listing/1")
        self.assertEqual(fields["price"], "450000")
        self.assertEqual(fields["sqft"], "1800")
        self.assertEqual(fields["beds"], "3")
        self.assertEqual(fields["baths"], "2")
        self.assertIn("Springfield", fields["location"])
        self.assertIn("IL 62701", fields["location"])

    def test_product_and_item_list(self):
        html = ld_html(
            {
                "@type": "ItemList",
                "itemListElement": [
                    {"@type": "Product", "url": "https://ex.test/p/1", "name": "Widget",
                     "offers": {"price": "19.99"}, "image": "https://ex.test/w.jpg"},
                    {"@type": "Product", "url": "https://ex.test/p/2", "name": "Gadget",
                     "offers": {"price": 5}},
                ],
            }
        )
        found = extract.json_ld_listings(html, "https://ex.test/")
        self.assertEqual(len(found), 2)
        self.assertEqual(found[0]["price"], "19.99")
        self.assertEqual(found[0]["image"], "https://ex.test/w.jpg")

    def test_graph_and_invalid_json(self):
        html = ld_html({"@graph": [{"@type": "Product", "url": "https://ex.test/p/9", "name": "X",
                                    "offers": {"price": 1}}]})
        self.assertEqual(len(extract.json_ld_listings(html)), 1)
        self.assertEqual(extract.json_ld_listings('<script type="application/ld+json">{oops</script>'), [])

    def test_listing_from_page_prefers_json_ld(self):
        html = ld_html(
            {"@type": "RealEstateListing", "url": "https://ex.test/listing/1",
             "offers": {"price": 450000}, "floorSize": {"value": 1800, "unitText": "SquareFoot"}}
        )
        record = extract.listing_from_page(
            url="https://ex.test/listing/1", title="Home",
            markdown="Some description text here, no numbers at all.",
            raw_html=html,
        )
        self.assertEqual(record["price"], "450000")
        self.assertEqual(record["sqft"], "1800")


class EmbeddedStateTests(unittest.TestCase):
    def test_next_data(self):
        data = {"props": {"pageProps": {"listing": {
            "listPrice": 525000,
            "beds": 4,
            "bathrooms": 2.5,
            "livingArea": 2400,
            "address": {"street": "9 Oak Ave", "city": "Denver", "state": "CO", "zip": "80202"},
            "dateListed": "2026-12-20T10:00:00Z",
        }}}}
        html = f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'
        fields = extract.embedded_state_fields(html)
        self.assertEqual(fields["price"], "525000")
        self.assertEqual(fields["beds"], "4")
        self.assertEqual(fields["baths"], "2.5")
        self.assertEqual(fields["sqft"], "2400")
        self.assertIn("Denver", fields["location"])
        self.assertEqual(fields["date"], "2026-12-20")

    def test_nested_json_string_cache(self):
        # Zillow hides listing data in a JSON string inside __NEXT_DATA__.
        inner = json.dumps({"QueryKey": {"property": {
            "bedrooms": 5, "bathrooms": 3, "livingArea": 2672, "price": 950000,
            "address": "8505 S Kings Cove Dr E, Salt Lake City, UT",
        }}})
        outer = json.dumps({"props": {"pageProps": {"componentProps": {
            "gdpClientCache": inner,
        }}}})
        html = f'<script id="__NEXT_DATA__" type="application/json">{outer}</script>'
        fields = extract.embedded_state_fields(html)
        self.assertEqual(fields["beds"], "5")
        self.assertEqual(fields["baths"], "3")
        self.assertEqual(fields["sqft"], "2672")
        self.assertEqual(fields["price"], "950000")
        self.assertIn("Salt Lake City", fields["location"])

    def test_string_price_rejected(self):
        html = '<script type="application/json">{"price": "Call for price"}</script>'
        self.assertNotIn("price", extract.embedded_state_fields(html))


class EmbeddedStateListingsTests(unittest.TestCase):
    def test_result_array_extraction(self):
        state = {
            "props": {"pageProps": {"searchPageState": {"cat1": {"searchResults": {"listResults": [
                {"zpid": "44102007", "detailUrl": "https://www.zillow.com/homedetails/5341-NW-180th-Ter/44102007_zpid/",
                 "price": "$415,000", "address": "5341 NW 180th Terrace, Miami Gardens, FL 33055",
                 "bedrooms": 4, "bathrooms": 2, "livingArea": 2100,
                 "imgSrc": "https://photos.zillowstatic.com/fp/abc123-p_d.jpg"},
                {"zpid": "999", "detailUrl": "/homedetails/999-Test-St/999_zpid/", "price": 100000,
                 "address": "999 Test St, Miami, FL 33101"},
            ]}}}}}}
        html = f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(state)}</script>'
        found = extract.embedded_state_listings(html, "https://www.zillow.com/homes/")
        self.assertEqual(len(found), 2)
        self.assertEqual(found[0]["price"], "$415,000")
        self.assertEqual(found[0]["beds"], "4")
        self.assertEqual(found[0]["sqft"], "2100")
        self.assertEqual(found[0]["image"], "https://photos.zillowstatic.com/fp/abc123-p_d.jpg")
        self.assertEqual(found[1]["url"], "https://www.zillow.com/homedetails/999-Test-St/999_zpid")


class RawHtmlCardsTests(unittest.TestCase):
    def test_cards_prefer_raw_html(self):
        # Firecrawl's sanitized html drops <img> tags that rawHtml keeps.
        html = '<a href="https://ex.test/listing/1"><h2>Sunny Home</h2></a>'
        raw = ('<a href="https://ex.test/listing/1"><img src="https://ex.test/photo.jpg">'
               '<h2>Sunny Home</h2><p>3 beds, nice yard</p></a>')
        found = extract.extract_listings(html=html, raw_html=raw, patterns=["/listing/"])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].get("image"), "https://ex.test/photo.jpg")


class ListingIdTests(unittest.TestCase):
    def test_query_identifier_preferred_over_path_segment(self):
        self.assertEqual(
            extract.listing_id("http://www.leepa.org/Scripts/PropertyQuery/PropertyQuery.aspx?STRAP=01-45-27-L1-05030.0130"),
            "01-45-27-L1-05030.0130")
        self.assertEqual(
            extract.listing_id("https://ex.test/propertydetails?caseNumber=495-894386"),
            "495-894386")
        self.assertEqual(
            extract.listing_id("https://www.zillow.com/homedetails/123-Main-St/12345_zpid"),
            "12345_zpid")


class DetailAuthorityTests(unittest.TestCase):
    def test_detail_page_overrides_table_price_but_keeps_specific_title(self):
        target = {"url": "https://ex.test/detail/1", "title": "01-45-27-L1-05030.0130",
                  "price": "$26,901.04", "location": ""}
        incoming = {"url": target["url"], "title": "Online Parcel Inquiry | Lee County Property Appraiser",
                    "title_kind": "page", "price": "$2,608.57", "location": "LEHIGH ACRES, FL"}
        extract.merge_listing_fields(target, incoming)
        self.assertEqual(target["price"], "$2,608.57")
        self.assertEqual(target["location"], "LEHIGH ACRES, FL")
        self.assertEqual(target["title"], "01-45-27-L1-05030.0130")

    def test_detail_page_title_wins_when_specific(self):
        target = {"url": "https://ex.test/detail/1", "title": "", "price": ""}
        incoming = {"url": target["url"], "title": "123 Main St, Springfield, IL",
                    "title_kind": "page", "price": "950000"}
        extract.merge_listing_fields(target, incoming)
        self.assertEqual(target["title"], "123 Main St, Springfield, IL")

    def test_image_fallback_resolves_relative_html_img(self):
        image = extract.extract_listing_image(
            html='<img src="/images/ReportWithNumbersInfo32.png"><img src="/photos/9f3ac2d1e4b5c6d7.jpg">',
            base_url="http://www.leepa.org/Scripts/PropertyQuery/PropertyQuery.aspx")
        self.assertEqual(image, "http://www.leepa.org/photos/9f3ac2d1e4b5c6d7.jpg")

    def test_image_fallback_takes_tax_map_image(self):
        image = extract.extract_listing_image(
            html='<img src="/images/help2_32.png">'
                 '<img src="https://gissvr.leepa.org/TaxMapImage/TaxMapImage.aspx?FolioID=10397351&amp;w=387&amp;h=290">',
            base_url="http://www.leepa.org/Scripts/PropertyQuery/PropertyQuery.aspx")
        self.assertIn("TaxMapImage", image or "")

    def test_image_fallback_skips_blank_spacers(self):
        image = extract.extract_listing_image(
            html='<img src="/CORE/Images/Common/blank.gif">', base_url="https://ex.test/")
        self.assertEqual(image, "")


class FieldExtractionTests(unittest.TestCase):
    def test_sqft_variants(self):
        self.assertEqual(extract.fields_from_text("1,450 sqft")["sqft"], "1,450")
        self.assertEqual(extract.fields_from_text("1,450 sq. ft.")["sqft"], "1,450")
        self.assertEqual(extract.fields_from_text("1,450 square feet")["sqft"], "1,450")
        self.assertEqual(extract.fields_from_text("1,450 ft²")["sqft"], "1,450")

    def test_placeholder_images_rejected(self):
        self.assertFalse(extract._usable_image("https://ex.test/placeholder.jpg"))
        self.assertFalse(extract._usable_image("https://ex.test/blank.gif"))
        self.assertTrue(extract._usable_image("https://ex.test/photo-123.jpg"))


if __name__ == "__main__":
    unittest.main()
