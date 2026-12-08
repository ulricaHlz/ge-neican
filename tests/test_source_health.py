import unittest
from pipeline.source_health import merge_health, should_check


class SourceHealthTests(unittest.TestCase):
    def test_repaired_endpoint_does_not_inherit_old_backoff_or_failure_count(self):
        row={'signature':'old','retry_after':'2026-12-09T00:00:00Z'}
        self.assertTrue(should_check(row,'2026-12-08T10:00:00Z',signature='fixed'))
        self.assertFalse(should_check(row,'2026-12-08T10:00:00Z',signature='old'))
        state=merge_health({'sources':{'X':dict(row,last_attempt_at='2026-12-08T08:00:00Z',status='error',consecutive_failures=4)}},[dict(checked_at='2026-12-08T10:00:00Z',health=[dict(source_id='X',signature='fixed',status='error')])])
        self.assertEqual(state['sources']['X']['consecutive_failures'],1)
        self.assertNotIn('retry_after',state['sources']['X'])

    def test_repeated_failed_attempts_back_off_but_skips_do_not_fake_new_reads(self):
        state = {}
        for hour in (0, 4, 8):
            at = f'2026-12-08T{hour:02d}:00:00+00:00'
            state = merge_health(state, [dict(checked_at=at, health=[dict(source_id='X', status='error', error='403')])])
        row = state['sources']['X']
        self.assertEqual(row['consecutive_failures'], 3)
        self.assertFalse(should_check(row, '2026-12-08T12:00:00+00:00'))
        skipped = merge_health(state, [dict(checked_at='2026-12-08T12:00:00Z', health=[dict(source_id='X', status='backoff')])])
        self.assertEqual(skipped['sources']['X']['last_attempt_at'], row['last_attempt_at'])
        self.assertEqual(skipped['sources']['X']['consecutive_failures'], 3)

    def test_success_resets_failures_and_duplicate_artifact_is_idempotent(self):
        failure = dict(checked_at='2026-12-08T00:00:00Z', health=[dict(source_id='X', status='error')])
        state = merge_health({}, [failure, failure])
        self.assertEqual(state['sources']['X']['consecutive_failures'], 1)
        state = merge_health(state, [dict(checked_at='2026-12-08T04:00:00Z', health=[dict(source_id='X', status='ok', recent_count=2)])])
        self.assertEqual(state['sources']['X']['consecutive_failures'], 0)
        self.assertEqual(state['sources']['X']['status'], 'ok')
        self.assertTrue(should_check(state['sources']['X'], '2026-12-08T05:00:00Z'))

    def test_unknown_dates_and_manual_sources_are_not_counted_as_current(self):
        state = merge_health({}, [dict(checked_at='2026-12-08T00:00:00Z', health=[
            dict(source_id='A', status='freshness_unknown', count=60),
            dict(source_id='B', status='manual_pending'),
            dict(source_id='C', status='dated_index', recent_date_only_count=1)])])
        self.assertEqual(state['counts'], {'freshness_unknown': 1, 'manual_pending': 1, 'dated_index': 1})
        self.assertEqual(state['current_timestamp_sources'], 0)
        self.assertEqual(state['current_date_only_sources'], 1)
