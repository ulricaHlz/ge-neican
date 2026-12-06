import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from pipeline.rss_feed import build_feed
from pipeline.digest_feed import topic_body


class FeedContentTests(unittest.TestCase):
    def event(self):
        return dict(event_id='visual', title='Example', time='2026-12-05', region='欧洲',
                    facts=[{'title': '事实小标题', 'text': 'Fact'}],
                    background=[{'title': '既有安排', 'text': 'Background & evidence'}],
                    concepts='Concept definition',
                    metrics=[{'label': '已拨款', 'value': '199亿欧元'}],
                    visuals=[{'type': 'progress', 'title': '拨款进度', 'value': 199, 'total': 283,
                              'unit': '亿欧元', 'note': '额度不等于支付'},
                             {'type': 'comparison', 'title': '方案比较',
                              'columns': [{'title': '原方案', 'items': ['第一项']}]},
                             {'type': 'flow', 'steps': ['签署', '拨付']},
                             {'type': 'list', 'items': ['证据清单']}],
                    charts=[{'title': '额度比较', 'unit': '亿欧元',
                             'data': [{'label': '计划额度', 'value': 900},
                                      {'label': '已拨付', 'value': 199}], 'note': '不同口径'}])

    def daily(self, event):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'index.json').write_text('["2026-12-05"]')
            (root / '2026-12-05.json').write_text(json.dumps({'items': [event]}))
            return ET.fromstring(build_feed(root)).find('channel/item')

    def assert_content(self, html):
        tree = ET.fromstring('<article>' + html + '</article>')
        text = ''.join(tree.itertext())
        for expected in ['事实小标题', '既有安排', 'Background & evidence', 'Concept definition',
                         '已拨款', '199亿欧元', '拨款进度', '70.3%', '199 / 283 亿欧元',
                         '额度不等于支付', '方案比较', '原方案', '第一项', '签署', '拨付',
                         '证据清单', '额度比较', '计划额度', '900 亿欧元', '不同口径']:
            self.assertIn(expected, text)
        self.assertIn('background:', html)
        self.assertNotIn('<script', html)

    def test_daily_feed_contains_existing_visuals_and_background(self):
        self.assert_content(self.daily(self.event()).findtext('description'))

    def test_period_topic_uses_same_supplementary_content(self):
        report = {'from': '2026-01-01', 'to': '2026-12-31'}
        self.assert_content(topic_body(report, self.event()))

    def test_presentational_change_keeps_guid_and_publication_date(self):
        event = self.event()
        before = self.daily({k: v for k, v in event.items() if k not in ('charts', 'metrics', 'visuals')})
        after = self.daily(event)
        self.assertEqual(before.findtext('guid'), after.findtext('guid'))
        self.assertEqual(before.findtext('pubDate'), after.findtext('pubDate'))

    def test_unsafe_text_and_invalid_numbers_cannot_become_markup_or_css(self):
        event = self.event()
        event['background'] = '<script>alert(1)</script>'
        event['metrics'] = [{'label': '<img onerror="bad">', 'value': 'A & B'}]
        event['visuals'] = [{'type': 'progress', 'value': float('nan'), 'total': 0}]
        event['charts'] = [{'data': [{'label': 'bad', 'value': float('inf')}]}]
        html = self.daily(event).findtext('description')
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('&lt;img', html)
        self.assertNotIn('<script', html)
        self.assertNotIn('width:nan', html)
        self.assertNotIn('width:inf', html)
