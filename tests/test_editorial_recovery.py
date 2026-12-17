import unittest
from pipeline.editorial_recovery import decide


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.args = dict(now='2026-12-18T00:00:00+00:00',
                         reviewed_at='2026-12-16T12:00:00+00:00',
                         inbox_at='2026-12-16T12:00:00+00:00',
                         original_state='unavailable', publication_active=False)

    def test_stale_editor_allows_bounded_recovery(self):
        self.assertEqual(decide(**self.args)['action'], 'recover')

    def test_recent_editor_skips(self):
        self.args['reviewed_at'] = '2026-12-17T23:00:00+00:00'
        self.assertEqual(decide(**self.args)['action'], 'skip')

    def test_running_original_editor_skips(self):
        self.args['original_state'] = 'active'
        self.assertEqual(decide(**self.args)['action'], 'skip')

    def test_active_publisher_skips(self):
        self.args['publication_active'] = True
        self.assertEqual(decide(**self.args)['action'], 'skip')

    def test_recent_handoff_skips_even_when_audit_old(self):
        self.args['inbox_at'] = '2026-12-17T23:30:00+00:00'
        self.assertEqual(decide(**self.args)['action'], 'skip')

    def test_missing_evidence_blocks(self):
        self.args['reviewed_at'] = None
        self.assertEqual(decide(**self.args)['action'], 'blocked')

    def test_future_evidence_blocks(self):
        self.args['reviewed_at'] = '2026-12-19T00:00:00+00:00'
        self.assertEqual(decide(**self.args)['action'], 'blocked')

    def test_naive_timestamp_blocks(self):
        self.args['reviewed_at'] = '2026-12-16T12:00:00'
        self.assertEqual(decide(**self.args)['action'], 'blocked')

    def test_recovery_continues_on_next_four_hour_round(self):
        self.args.update(reviewed_at='2026-12-17T20:00:00+00:00',
                         inbox_at='2026-12-17T20:00:00+00:00', recovery_mode=True)
        self.assertEqual(decide(**self.args)['action'], 'recover')

    def test_continuation_waits_for_recent_handoff(self):
        self.args.update(reviewed_at='2026-12-17T23:30:00+00:00',
                         inbox_at='2026-12-17T23:30:00+00:00', recovery_mode=True)
        self.assertEqual(decide(**self.args)['action'], 'skip')
