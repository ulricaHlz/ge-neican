from datetime import date
import unittest

from pipeline.news_history import render_history, validate_history


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.row = {'history': [
            {'date': '2026-11', 'title': 'Earlier decision', 'text': 'Original <statement>',
             'sources': [{'name': 'Official', 'url': 'https://example.com/decision'}]},
            {'date': '2026-12-05', 'title': 'Follow-up', 'text': 'A subsequent event',
             'sources': [{'name': 'Local news', 'url': 'https://example.org/report'}]}]}

    def test_optional_history_never_creates_an_empty_heading(self):
        self.assertEqual(render_history({}), '')
        self.assertEqual(render_history({'history': []}), '')

    def test_dates_sources_and_text_remain_readable_and_safe(self):
        html = render_history(self.row)
        self.assertIn('历史事件时间线', html)
        self.assertIn('2026-11', html)
        self.assertNotIn('2026-11-01', html)
        self.assertIn('Original &lt;statement&gt;', html)
        self.assertIn('https://example.com/decision', html)
        self.assertIn('dashed', html)
        self.assertIn('border-radius:50%', html)

    def test_missing_evidence_and_future_history_are_rejected(self):
        self.assertEqual(validate_history(self.row, date(2026, 12, 6)), [])
        self.row['history'][0]['sources'] = []
        self.assertTrue(validate_history(self.row, date(2026, 12, 6)))
        self.row['history'][0]['sources'] = [{'url': 'javascript:alert(1)'}]
        self.assertTrue(validate_history(self.row, date(2026, 12, 6)))
        self.row['history'][0]['date'] = '2027-01-01'
        self.assertTrue(validate_history(self.row, date(2026, 12, 6)))
