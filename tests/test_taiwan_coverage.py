import json
from pathlib import Path
import unittest
from pipeline.lead_queue import build_queue, short_summary
from pipeline.news_monitor import parse_index, select_sources

ROOT = Path(__file__).resolve().parents[1]


class TaiwanCoverageTests(unittest.TestCase):
    def test_dedicated_sources_are_automatic_in_existing_urgent_lane(self):
        sources = json.loads((ROOT / 'registry/sources.json').read_text(encoding='utf-8'))
        urgent = {s['id']: s for s in select_sources(sources, 'urgent')}
        for key in ['TW_CNA_POLITICS', 'TW_CNA_CROSS_STRAIT', 'TW_MNA_DEFENCE', 'CN_PEOPLE_SOCIETY']:
            self.assertIn(key, urgent)
            self.assertNotEqual(urgent[key]['method'], 'manual')

    def test_concrete_strait_developments_reach_bounded_summary_without_approval(self):
        now = '2026-12-26T13:00:00+00:00'
        titles = ['台湾岛以东海域海上交通专项执法结束', 'M1A2T首度參與聯勇測考', '中共解放軍臺海周邊活動']
        raw = [dict(candidate_id=str(i), title=t, url=f'https://example.com/{i}',
                    content_changed_at=now, first_seen_at=now) for i, t in enumerate(titles)]
        raw += [dict(candidate_id=f'r{i}', title='Routine political remarks', url=f'https://example.com/r{i}',
                     content_changed_at=now, first_seen_at=now) for i in range(40)]
        queue = build_queue(raw, [], [], [], now)
        summary = short_summary(queue, 10)
        self.assertTrue(set(titles).issubset({e['title'] for e in summary['items']}))
        for entry in queue['entries']:
            if entry['title'] in titles:
                self.assertEqual(entry['priority_hint'], 2)
                self.assertEqual(entry['status'], 'pending')
                self.assertEqual(entry['verification'], 'pending')

    def test_cna_calendar_date_and_channel_scope(self):
        sources = json.loads((ROOT / 'registry/sources.json').read_text(encoding='utf-8'))
        source = next(s for s in sources if s['id'] == 'TW_CNA_POLITICS')
        rows = parse_index(b'<a href="/news/aipl/202612240102.aspx">M1A2T</a><a href="/news/aspt/202612240001.aspx">Sport</a>', source)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['source_date'], '2026-12-24')
        self.assertIsNone(rows[0]['published_at'])
