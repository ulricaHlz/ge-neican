import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from pipeline.reviewed_publish import publish_directory
from pipeline.rss_feed import event_date
from pipeline.editorial_intake import ingest_directory


class HistoryEnrichmentTests(unittest.TestCase):
    def setUp(self):
        self.old = dict(event_id='old', time='2026-12-05', title='Existing headline',
                        facts='Existing attributed facts, not re-reviewed in this history pass.',
                        region='亚洲', category='政治', verification_status='legacy',
                        sources=[{'url': 'https://example.org/current'}])
        self.patch = dict(event_id='old', change_kind='history_enrichment',
                          history=[dict(date='2020', title='Earlier institutional decision',
                              text='The institution announced the earlier framework.',
                              sources=[{'name': 'Institution', 'url': 'https://example.org/history'}])],
                          evidence_notes='Read the historical document; current claim not regraded.',
                          history_review=dict(value_rationale='Explains the present institution',
                              source_checks=[dict(url='https://example.org/history',
                                  read_status='read', supports_claim=True, original_origin='Institution',
                                  read_at='2026-12-06T12:00:00+00:00')]))
        self.bundle = dict(decision='approved', editor_mode='automated',
                           reviewed_by='automated history editor', reviewed_at='2026-12-06T13:00:00+00:00',
                           items=[self.patch])

    def publish(self, root, bundle):
        (root / 'index.json').write_text('["2026-12-05"]')
        (root / '2026-12-05.json').write_text(json.dumps({'items': [self.old]}))
        (root / 'reviewed').mkdir()
        (root / 'reviewed/history.json').write_text(json.dumps(bundle))
        return publish_directory(root, root / 'reviewed', '2026-12-06T14:00:00+00:00', True)

    def test_sourced_cross_year_context_does_not_regrade_or_republish_current_claim(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            result = self.publish(root, self.bundle)
            row = json.loads((root / '2026-12-05.json').read_text(encoding='utf-8'))['items'][0]
            for field, value in self.old.items(): self.assertEqual(row[field], value)
            self.assertEqual(row['history'][0]['date'], '2020')
            self.assertEqual(event_date(row), event_date(self.old))
            self.assertEqual(result['history_enriched'], 1)
            self.assertEqual(result['updated'], 0)

    def test_history_only_route_cannot_change_current_facts_or_create_news(self):
        for change in ('facts', 'event_id', 'source_checks'):
            bundle = copy.deepcopy(self.bundle)
            item = bundle['items'][0]
            if change == 'facts': item['facts'] = 'Unauthorized new result'
            elif change == 'event_id': item['event_id'] = 'unknown'
            else: item['history_review']['source_checks'] = []
            with TemporaryDirectory() as directory:
                root = Path(directory)
                with self.assertRaises(ValueError): self.publish(root, bundle)
                self.assertFalse((root / 'publication/history.json').exists())

    def test_minimal_background_patch_survives_the_actual_editorial_handoff(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'index.json').write_text('["2026-12-05"]')
            (root / '2026-12-05.json').write_text(json.dumps({'items': [self.old]}))
            (root / 'editorial-inbox').mkdir()
            run = dict(run_id='history-pass', reviewed_by=self.bundle['reviewed_by'],
                       reviewed_at=self.bundle['reviewed_at'], approved=[self.patch], held=[], rejected=[])
            (root / 'editorial-inbox/pass.json').write_text(json.dumps(run))
            intake = ingest_directory(root, root / 'editorial-inbox', '2026-12-06T14:00:00+00:00', True)
            self.assertEqual((intake['approved'], intake['held']), (1, 0))
            result = publish_directory(root, root / 'reviewed', '2026-12-06T14:00:00+00:00', True)
            self.assertEqual((result['added'], result['updated'], result['history_enriched']), (0, 0, 1))
