import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from pipeline.rss_feed import build_feed, region_title, isolate_feed


class RssTests(unittest.TestCase):
    def test_new_subscription_separates_old_reader_identity_without_changing_news_dates(self):
        source = b'<rss version="2.0"><channel><item><guid isPermaLink="false">ge-neican:one</guid><pubDate>Sun, 06 Dec 2026 00:00:00 GMT</pubDate><title>News</title></item></channel></rss>'
        first = ET.fromstring(isolate_feed(source, 'feeds/latest.xml'))
        second = ET.fromstring(isolate_feed(source, 'feeds/latest.xml'))
        self.assertNotEqual(first.findtext('channel/item/guid'), 'ge-neican:one')
        self.assertEqual(first.findtext('channel/item/guid'), second.findtext('channel/item/guid'))
        self.assertEqual(first.findtext('channel/item/pubDate'), 'Sun, 06 Dec 2026 00:00:00 GMT')
        self.assertEqual(first.find('channel/{http://www.w3.org/2005/Atom}link').attrib['href'],
                         'https://ulricahlz.github.io/ge-neican/feeds/latest.xml')

    def test_region_title_uses_existing_metadata_without_guessing(self):
        self.assertEqual(region_title({'title': '新闻', 'region': '亚洲'}), '【亚洲】新闻')
        self.assertEqual(region_title({'title': '新闻', 'region': '欧洲', 'regions': ['欧洲', '美洲']}),
                         '【欧洲·美洲】新闻')
        self.assertEqual(region_title({'title': '【非洲】新闻', 'region': '非洲'}), '【非洲】新闻')
        self.assertEqual(region_title({'title': '新闻', 'region': '未知'}), '【地区待核】新闻')

    def test_public_deduplication_xml_escaping_and_stable_identity(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "index.json").write_text('["2026-12-06", "2026-12-05"]')
            for day, title in [("2026-12-06", "New <news> & update"), ("2026-12-05", "Old")]:
                rows = [{"event_id": "one", "title": title, "region": "亚洲", "time": day, "facts": "A & B",
                         "sources": [{"name": "Source <A>", "url": "https://example.com/news?a=1&b=2"},
                                     {"name": "Unsafe", "url": "javascript:alert(1)"}]},
                        {"event_id": "reserve", "title": "Hidden", "time": day, "display_level": "C"}]
                (root / f"{day}.json").write_text(json.dumps({"items": rows}))
            xml = ET.fromstring(build_feed(root))
            items = xml.findall("channel/item")
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0].findtext("title"), "【亚洲】New <news> & update")
            self.assertEqual(items[0].findtext("guid"), "ge-neican:one")
            self.assertIn("GMT", items[0].findtext("pubDate"))
            body = ET.fromstring("<div>" + items[0].findtext("description") + "</div>")
            self.assertEqual(body.findtext("p"), "A & B")
            links = body.findall("p/a")
            self.assertEqual(len(links), 1)
            self.assertEqual(links[0].text, "Source <A>")
            self.assertEqual(links[0].attrib["href"], "https://example.com/news?a=1&b=2")
            self.assertNotIn("https://", "".join(body.itertext()))
