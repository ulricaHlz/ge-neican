import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.workflow_report import build_report

NOW = '2026-12-08T06:00:00+00:00'


class WorkflowReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.put('data/index.json', ['2026-12-07'])
        self.put('data/2026-12-07.json', {'items': []})
        self.put('registry/editorial_preferences.json', {})
        self.put('registry/theater-watch.json', {'theaters': [dict(name='俄乌战区', tag='俄乌')],
                                                 'daily_update_goal': {'minimum_distinct_events_per_theater': 5}})

    def put(self, path, data):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data), encoding='utf-8')

    def test_approved_without_receipt_or_public_record_is_not_published(self):
        self.put('data/editorial-runs/run.json', dict(run_id='run', reviewed_at=NOW,
                 decisions=[dict(lead_id='x', title='X', decision='approved', reason='Read', approval_file='x.json')]))
        self.put('data/reviewed/x.json', {'items': [{'event_id': 'x'}]})
        report = build_report(self.root, NOW)
        self.assertEqual(report['latest_editorial']['stored_event_ids'], [])
        self.assertEqual(report['latest_editorial']['approved_not_stored'], ['x'])
        self.assertEqual(report['deployment']['status'], 'not_checked')

    def test_theater_counts_distinct_current_changes_excluding_backfills_and_history(self):
        base = dict(region='欧洲', time='2026-12-07', theaters=['俄乌'])
        rows = [dict(base, event_id='new', published_at=NOW),
                dict(base, event_id='updated', published_at='2026-12-01T01:00:00Z',
                     updates=[dict(at=NOW, kind='substantive_update'), dict(at=NOW, kind='claim_revision')]),
                dict(base, event_id='history', updates=[dict(at=NOW, kind='history_enrichment')]),
                dict(base, event_id='old', time='2026-01-01', published_at=NOW)]
        self.put('data/2026-12-07.json', {'items': rows + [rows[0]]})
        counts = build_report(self.root, NOW)['theaters']['俄乌战区']
        self.assertEqual(counts['event_ids'], ['new', 'updated'])
        self.assertEqual(counts['minimum_gap'], 3)

    def test_acceptance_must_match_revision_time_and_all_feed_checks(self):
        evidence = dict(status='verified', revision='other', checked_at=NOW,
                        paths=['release.json', 'index.html', 'data/index.json', 'data/2026-12-07.json',
                               *['feeds/' + n + '.xml' for n in ('latest', 'weekly', 'monthly', 'yearly')]])
        self.assertNotEqual(build_report(self.root, NOW, 'wanted', evidence)['deployment']['status'], 'verified')
        evidence['revision'] = 'wanted'
        self.assertEqual(build_report(self.root, NOW, 'wanted', evidence)['deployment']['status'], 'verified')
        evidence['paths'].remove('feeds/yearly.xml')
        self.assertNotEqual(build_report(self.root, NOW, 'wanted', evidence)['deployment']['status'], 'verified')
        evidence['checked_at'] = '2026-12-09T06:00:00Z'
        self.assertNotEqual(build_report(self.root, NOW, 'wanted', evidence)['deployment']['status'], 'verified')

    def test_removed_platform_overrides_historical_unknown_receipt(self):
        self.put('registry/audio-policy.json', {'ximalaya': {'enabled': False}})
        self.put('data/audio-runs/latest.json', {'finished_at': NOW, 'discovery': {'ximalaya': 'coverage_unknown'}})
        self.assertEqual(build_report(self.root, NOW)['audio']['ximalaya'], 'not_required_by_user')

    def test_current_audio_execution_does_not_hide_blocked_handoff(self):
        self.put('data/audio-runs/latest.json', dict(finished_at=NOW, failed_this_run=0,
                 pending_total=0, completed_total=14, completed_unique_episodes=13,
                 lead_handoff=dict(status='pending_public_approval', lead_count=9,
                                   error='PRIVATE ERROR TEXT', private_path='C:/private')))
        audio = build_report(self.root, NOW)['audio']
        self.assertEqual(audio['status'], 'attention')
        self.assertEqual(audio['execution_status'], 'receipt_current')
        self.assertEqual(audio['completed_unique_episodes'], 13)
        self.assertEqual(audio['handoff'], dict(status='pending_public_approval', lead_count=9))
        self.assertNotIn('PRIVATE ERROR TEXT', json.dumps(audio))
        self.assertNotIn('C:/private', json.dumps(audio))

    def test_user_private_leads_choice_is_not_reported_as_an_execution_failure(self):
        self.put('data/audio-runs/latest.json', dict(finished_at=NOW,
                 lead_handoff=dict(status='private_by_user', lead_count=9)))
        audio = build_report(self.root, NOW)['audio']
        self.assertEqual(audio['handoff'], dict(status='private_by_user', lead_count=9))
        self.assertEqual(audio['status'], 'receipt_current')

    def test_relay_execution_only_copies_statistics_not_private_source_details(self):
        self.put('data/relay-state.json', dict(inputs=[], execution=dict(
                 checked_at=NOW, status='source_access_limited', sources_checked=2,
                 sources_available=1, sources_unavailable=1, source_id='PRIVATE CHAT',
                 error='PRIVATE ERROR')))
        report = build_report(self.root, NOW)
        self.assertEqual(report['relay_execution']['sources_unavailable'], 1)
        self.assertEqual(report['relay_execution']['status'], 'source_access_limited')
        self.assertNotIn('PRIVATE CHAT', json.dumps(report))
        self.assertNotIn('PRIVATE ERROR', json.dumps(report))

    def test_untrusted_handoff_status_cannot_leak_private_text(self):
        self.put('data/audio-runs/latest.json', dict(finished_at=NOW,
                 lead_handoff=dict(status='C:/private', lead_count='PRIVATE TEXT')))
        audio = build_report(self.root, NOW)['audio']
        self.assertEqual(audio['handoff'], dict(status='unknown'))
        self.assertNotIn('C:/private', json.dumps(audio))
        self.assertNotIn('PRIVATE TEXT', json.dumps(audio))

    def test_missing_stale_and_failed_audio_are_not_healthy(self):
        self.assertEqual(build_report(self.root, NOW)['audio']['status'], 'unknown')
        self.put('data/audio-runs/latest.json', dict(finished_at='2026-12-07T00:00:00Z', failed_this_run=0))
        self.assertEqual(build_report(self.root, NOW)['audio']['status'], 'stale')
        self.put('data/audio-runs/latest.json', dict(finished_at=NOW, failed_this_run=1))
        self.assertEqual(build_report(self.root, NOW)['audio']['status'], 'attention')

    def test_report_never_copies_transcripts_private_paths_or_raw_receipts(self):
        self.put('data/audio-runs/latest.json', dict(finished_at=NOW, failed_this_run=0,
                 transcript='PRIVATE FULL TEXT', private_path='C:/private', completed_total=6))
        text = json.dumps(build_report(self.root, NOW))
        self.assertNotIn('PRIVATE FULL TEXT', text)
        self.assertNotIn('C:/private', text)
        self.assertEqual(json.loads(text)['audio']['completed_total'], 6)

    def test_stored_requires_receipt_and_public_record_and_is_not_online_acceptance(self):
        self.put('data/editorial-runs/run.json', dict(run_id='run', reviewed_at=NOW,
                 decisions=[dict(lead_id='lead-x', title='X', decision='approved', reason='Read', approval_file='x.json')]))
        self.put('data/reviewed/x.json', {'items': [{'event_id': 'x', 'candidate_ids': ['lead-x']}]})
        self.put('data/publication/x.json', dict(input_file='x.json', stored_at=NOW,
                 events=[dict(event_id='x', reviewed_at=NOW)]))
        self.assertEqual(build_report(self.root, NOW)['latest_editorial']['stored_event_ids'], [])
        self.put('data/2026-12-07.json', {'items': [dict(event_id='x', time='2026-12-07', region='亚洲', published_at=NOW)]})
        report = build_report(self.root, NOW)
        self.assertEqual(report['latest_editorial']['stored_event_ids'], ['x'])
        self.assertEqual(report['latest_editorial']['approved_not_stored'], [])
        self.assertEqual(report['deployment']['status'], 'not_checked')
