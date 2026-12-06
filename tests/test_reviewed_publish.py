import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.reviewed_publish import publish_directory


class ReviewedPublishTests(unittest.TestCase):
    def test_raw_input_is_rejected_without_partial_publication(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / 'reviewed'
            inputs.mkdir()
            (root / 'index.json').write_text('[]')
            (inputs / 'raw.json').write_text(json.dumps({'decision': 'pending', 'items': []}))
            with self.assertRaises(ValueError):
                publish_directory(root, inputs, '2026-12-06T10:00:00+00:00', apply=True)
            self.assertEqual((root / 'index.json').read_text(), '[]')

    def test_approved_publish_retains_identity_and_is_idempotent(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = root / 'reviewed'
            inputs.mkdir()
            (root / 'index.json').write_text('["2026-12-05"]')
            (root / '2026-12-05.json').write_text(json.dumps({'items': [
                {'event_id': 'one', 'title': 'Old', 'time': '2026-12-05', 'facts': 'Earlier facts'}]}))
            item = dict(event_id='one', title='Updated', time='2026-12-05', facts='Reviewed facts',
                        region='亚洲', category='政治', verification='B', importance_score=80,
                        sources=[{'url': 'https://example.com/a'}, {'url': 'https://example.org/b'}],
                        evidence_notes='Both pages checked; attributed statement only',
                        first_discovered_at='2026-12-06T08:00:00+00:00')
            bundle = {'decision': 'approved', 'reviewed_by': 'fixture reviewer',
                      'reviewed_at': '2026-12-06T09:00:00+00:00', 'items': [item]}
            (inputs / 'first.json').write_text(json.dumps(bundle) + '\n')
            plan = publish_directory(root, inputs, '2026-12-06T10:00:00+00:00')
            self.assertEqual(plan['updated'], 1)
            self.assertEqual(json.loads((root / '2026-12-05.json').read_text())['items'][0]['title'], 'Old')
            result = publish_directory(root, inputs, '2026-12-06T10:00:00+00:00', apply=True)
            self.assertEqual(result['updated'], 1)
            row = json.loads((root / '2026-12-05.json').read_text(encoding='utf-8'))['items'][0]
            self.assertEqual(row['event_id'], 'one')
            self.assertEqual(row['time'], '2026-12-05')
            self.assertEqual(row['facts'], 'Reviewed facts')
            self.assertNotIn('reviewed_by', row)
            receipt = json.loads((root / 'publication/first.json').read_text(encoding='utf-8'))
            self.assertEqual(receipt['events'][0]['review_to_store_seconds'], 3600)
            self.assertIsNone(receipt['events'][0]['source_to_store_seconds'])
            self.assertEqual(receipt['events'][0]['previous_record']['title'], 'Old')
            original = (inputs / 'first.json').read_bytes()
            (inputs / 'first.json').write_bytes(original.replace(b'\r\n', b'\n') if b'\r\n' in original
                                               else original.replace(b'\n', b'\r\n'))
            again = publish_directory(root, inputs, '2026-12-06T11:00:00+00:00', apply=True)
            self.assertEqual(again['updated'], 0)
            self.assertEqual(again['skipped_bundles'], 1)
            bundle['items'][0]['time'] = '2026-12-06'
            (inputs / 'second.json').write_text(json.dumps(bundle))
            with self.assertRaises(ValueError):
                publish_directory(root, inputs, '2026-12-06T12:00:00+00:00', apply=True)
