import copy
import unittest
import xml.etree.ElementTree as ET

from pipeline.digest_feed import build_topic_feed, topic_body, topic_filename


class TopicFeedTests(unittest.TestCase):
    def setUp(self):
        self.report = {'mode': 'reviewed', 'from': '2026-11-30', 'to': '2026-12-06',
                       'coverage': '仅覆盖已核验节点', 'items': [
                           {'event_id': 'topic-a', 'title': 'An event & its progress', 'region': '欧洲', 'time': '2026-12-01',
                            'facts': 'Evidence <checked>', 'timeline': [
                                {'date': '2026-12-03', 'title': 'New step', 'text': 'New evidence',
                                 'sources': [{'name': 'Official', 'url': 'https://example.com/news'}]}],
                            'current_status': 'Awaiting confirmation', 'coverage_note': 'Partial coverage'},
                           {'event_id': 'topic-b', 'title': 'Another event', 'region': '非洲', 'time': '2026-12-02', 'facts': 'Fact'},
                           {'event_id': 'private', 'title': 'Hidden', 'time': '2026-12-02', 'display_level': 'C'}]}

    def test_each_public_topic_is_its_own_item_with_stable_identity(self):
        xml = ET.fromstring(build_topic_feed(self.report, 'weekly'))
        items = xml.findall('channel/item')
        self.assertEqual([x.findtext('title') for x in items], ['【欧洲】An event & its progress', '【非洲】Another event'])
        self.assertEqual(items[0].findtext('guid'), 'ge-neican:topic:weekly:topic-a')
        self.assertIn('03 Dec 2026', items[0].findtext('pubDate'))
        revised = copy.deepcopy(self.report)
        revised['to'] = '2026-12-07'
        revised['items'][0]['facts'] = 'Corrected facts'
        self.assertEqual([x.text for x in ET.fromstring(build_topic_feed(revised, 'weekly')).findall('channel/item/guid')],
                         [x.findtext('guid') for x in items])
        self.assertNotEqual(items[0].findtext('guid'),
                            ET.fromstring(build_topic_feed(self.report, 'monthly')).findtext('channel/item/guid'))

    def test_timeline_sources_coverage_and_html_safety(self):
        html = topic_body(self.report, self.report['items'][0])
        self.assertIn('Evidence &lt;checked&gt;', html)
        self.assertIn('New step', html)
        self.assertIn('https://example.com/news', html)
        self.assertIn('仅覆盖已核验节点', html)
        self.assertIn('Partial coverage', html)
        self.assertNotIn('../', topic_filename('weekly', '../untrusted/id'))

    def test_reading_layout_separates_dates_from_titles_and_puts_status_first(self):
        html = topic_body(self.report, self.report['items'][0])
        tree = ET.fromstring('<article>' + html + '</article>')
        self.assertLess(html.index('Awaiting confirmation'), html.index('New step'))
        self.assertEqual(tree.findall('.//h3'), [])
        self.assertEqual(tree.findall('.//h2'), [])
        dates = tree.findall('.//div/div/p/small')
        self.assertTrue(any('2026-12-03' in ''.join(node.itertext()) for node in dates))
        self.assertIn('border-left:', html)
        self.assertNotIn('节点来源：', html)
        self.assertTrue(tree.findall('.//div/div/span[@aria-hidden="true"]'))
        self.assertEqual(tree.findtext('.//div/div/h4'), 'New step')
        self.assertTrue(all('●' not in ''.join(node.itertext()) for node in dates))

    def test_raw_period_is_not_published(self):
        self.report['mode'] = 'raw'
        with self.assertRaises(ValueError):
            build_topic_feed(self.report, 'weekly')
