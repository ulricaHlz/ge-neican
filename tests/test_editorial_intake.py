import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.editorial_intake import ingest_directory
from pipeline.reviewed_publish import publish_directory


class EditorialIntakeTests(unittest.TestCase):
    def setUp(self):
        self.item = dict(event_id='real-event', title='Verified announcement', time='2026-12-06',
                         facts='The ministry announced a policy; implementation is not claimed.',
                         region='亚洲', category='政治', verification='B', importance_score=70,
                         evidence_notes='Both source pages were read.',
                         sources=[{'url': 'https://www.mofa.go.jp/press/notice.html'},
                                  {'url': 'https://example.org/report'}],
                         editorial_review=dict(value_rationale='A material policy change',
                             material_uncertainty=False, claim_status='official_announcement',
                             claim_type='policy_announcement', source_checks=[
                                 dict(url='https://www.mofa.go.jp/press/notice.html', source_kind='official',
                                      read_status='read', supports_claim=True, original_origin='ministry',
                                      read_at='2026-12-06T12:00:00+00:00'),
                                 dict(url='https://example.org/report', read_status='read',
                                      supports_claim=True, original_origin='newsroom',
                                      read_at='2026-12-06T12:01:00+00:00')]))
        self.run = dict(run_id='20261206-2000', reviewed_by='automated fixture editor',
                        reviewed_at='2026-12-06T12:02:00+00:00', approved=[self.item],
                        held=[dict(lead_id='unconfirmed', title='Unconfirmed result',
                                   reason='Only a single-party claim is available', sources=[])], rejected=[])
        self.now = '2026-12-06T12:03:00+00:00'

    def setup_root(self, directory, run=None):
        root = Path(directory)
        (root / 'index.json').write_text('[]')
        inbox = root / 'editorial-inbox'
        inbox.mkdir()
        (inbox / 'run.json').write_text(json.dumps(run or self.run) + '\n')
        return root, inbox

    def test_single_handoff_publishes_approved_and_retains_held_reason(self):
        with TemporaryDirectory() as directory:
            root, inbox = self.setup_root(directory)
            result = ingest_directory(root, inbox, self.now, apply=True)
            self.assertEqual(result['approved'], 1)
            self.assertEqual(result['held'], 1)
            self.assertEqual((root / 'index.json').read_text(encoding='utf-8'), '[]')
            stored = publish_directory(root, root / 'reviewed', self.now, apply=True)
            self.assertEqual(stored['added'], 1)
            rows = json.loads((root / '2026-12-06.json').read_text(encoding='utf-8'))['items']
            self.assertEqual([r['event_id'] for r in rows], ['real-event'])
            audit = json.loads((root / 'editorial-runs/run.json').read_text(encoding='utf-8'))
            self.assertTrue(any(d['decision'] == 'held' and 'single-party' in d['reason']
                                for d in audit['decisions']))
            original = (inbox / 'run.json').read_bytes()
            (inbox / 'run.json').write_bytes(original.replace(b'\r\n', b'\n') if b'\r\n' in original
                                             else original.replace(b'\n', b'\r\n'))
            self.assertEqual(ingest_directory(root, inbox, self.now, apply=True)['skipped'], 1)
            self.assertEqual(publish_directory(root, root / 'reviewed', self.now, apply=True)['added'], 0)

    def test_bad_approval_is_held_without_blocking_valid_one(self):
        run = copy.deepcopy(self.run)
        bad = copy.deepcopy(self.item)
        bad.update(event_id='uncertain-event')
        bad['editorial_review']['material_uncertainty'] = True
        run['approved'].append(bad)
        with TemporaryDirectory() as directory:
            root, inbox = self.setup_root(directory, run)
            result = ingest_directory(root, inbox, self.now, apply=True)
            self.assertEqual((result['approved'], result['held']), (1, 2))
            audit = json.loads((root / 'editorial-runs/run.json').read_text(encoding='utf-8'))
            self.assertTrue(any('uncertainty' in d['reason'] for d in audit['decisions']))

    def test_held_only_run_is_recorded_and_input_is_immutable(self):
        run = copy.deepcopy(self.run)
        run['approved'] = []
        with TemporaryDirectory() as directory:
            root, inbox = self.setup_root(directory, run)
            result = ingest_directory(root, inbox, self.now, apply=True)
            self.assertEqual((result['approved'], result['held']), (0, 1))
            self.assertFalse((root / 'reviewed').exists())
            run['held'][0]['reason'] = 'Changed after processing'
            (inbox / 'run.json').write_text(json.dumps(run))
            with self.assertRaises(ValueError):
                ingest_directory(root, inbox, self.now, apply=True)

    def test_missing_reason_and_future_review_cannot_silently_succeed(self):
        for change in ('reason', 'reviewed_at'):
            run = copy.deepcopy(self.run)
            if change == 'reason': run['held'][0].pop('reason')
            else: run['reviewed_at'] = '2026-12-07T12:00:00+00:00'
            with TemporaryDirectory() as directory:
                root, inbox = self.setup_root(directory, run)
                with self.assertRaises(ValueError):
                    ingest_directory(root, inbox, self.now, apply=True)
                self.assertFalse((root / 'editorial-runs/run.json').exists())
