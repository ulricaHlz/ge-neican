import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pipeline'))
from pipeline.event_merge import merge_directory, record_hash
from pipeline.reviewed_publish import publish_directory
from stage_pages import alias_page


class EventMergeTests(unittest.TestCase):
    def test_old_article_page_has_redirect_and_visible_fallback_link(self):
        html = alias_page('first')
        self.assertIn('http-equiv="refresh"', html)
        self.assertIn('查看同一事件的现有记录', html)
        self.assertIn('https://ulricahlz.github.io/ge-neican/news/', html)

    def prepare(self, root):
        target = dict(event_id='first', time='2026-12-06', region='亚洲', category='经济', verification='B',
                      title='Original report', facts='Original facts', published_at='2026-12-07T20:00:00Z',
                      sources=[{'name': 'Source', 'url': 'https://news.example/specific-report'}])
        duplicate = dict(target, event_id='second', title='Duplicate report', published_at='2026-12-07T20:10:00Z')
        duplicate['sources'] = target['sources'] + [{'name': 'Extra', 'url': 'https://other.example/report'}]
        (root / 'index.json').write_text('["2026-12-06"]', encoding='utf-8')
        (root / '2026-12-06.json').write_text(json.dumps({'items': [target, duplicate]}), encoding='utf-8')
        inbox = root / 'event-merges'; inbox.mkdir()
        request = dict(target_event_id='first', duplicate_event_id='second', target_hash=record_hash(target),
                       duplicate_hash=record_hash(duplicate), reviewed_by='automated fixture reviewer',
                       reviewed_at='2026-12-07T20:20:00Z', reason='Same concrete action, date and parties; no new facts proposed')
        (inbox / 'one.json').write_text(json.dumps(request), encoding='utf-8')
        return target, duplicate, inbox

    def test_explicit_merge_preserves_first_identity_and_retains_removed_record(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary); target, duplicate, inbox = self.prepare(root)
            self.assertEqual(merge_directory(root, inbox, apply=True)['merged'], 1)
            rows = json.loads((root / '2026-12-06.json').read_text(encoding='utf-8'))['items']
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['published_at'], target['published_at'])
            self.assertEqual(rows[0]['facts'], target['facts'])
            self.assertEqual(len(rows[0]['sources']), 2)
            audit = json.loads((root / 'event-merge-runs/one.json').read_text(encoding='utf-8'))
            self.assertEqual(audit['duplicate_record'], duplicate)
            self.assertEqual(json.loads((root / 'event-aliases.json').read_text())['second'], 'first')
            self.assertEqual(merge_directory(root, inbox, apply=True)['merged'], 0)
            approvals = root / 'reviewed'; approvals.mkdir()
            (approvals / 'retry.json').write_text(json.dumps(dict(decision='approved', reviewed_by='fixture',
                reviewed_at='2026-12-07T20:30:00Z', items=[{'event_id': 'second'}])), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'canonical event first'):
                publish_directory(root, approvals, '2026-12-07T20:31:00Z', apply=True)

    def test_stale_record_hash_rejects_without_changing_archives(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary); _, _, inbox = self.prepare(root)
            p = root / '2026-12-06.json'; d = json.loads(p.read_text());d['items'][0]['facts'] = 'New progress'
            p.write_text(json.dumps(d)); before = p.read_bytes()
            with self.assertRaisesRegex(ValueError, 'changed'):
                merge_directory(root, inbox, apply=True)
            self.assertEqual(p.read_bytes(), before)
            self.assertFalse((root / 'event-aliases.json').exists())

    def test_merge_cannot_introduce_new_facts_or_target_a_different_date(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary); _, _, inbox = self.prepare(root)
            p = inbox / 'one.json'; d = json.loads(p.read_text());d['facts'] = 'Unreviewed claim'
            p.write_text(json.dumps(d))
            with self.assertRaises(ValueError):merge_directory(root, inbox, apply=True)
