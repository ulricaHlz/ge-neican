from datetime import datetime, timezone
import unittest
from unittest.mock import patch
from pipeline.discovery_watchdog import check, decide

NOW = datetime(2026, 12, 13, 0, tzinfo=timezone.utc)


def run(identifier=1, created='2026-12-12T10:00:00Z', status='completed', conclusion='success', branch='main'):
    return dict(id=identifier, created_at=created, status=status, conclusion=conclusion, head_branch=branch)


class DiscoveryRecoveryTests(unittest.TestCase):
    def test_overdue_success_dispatches(self):
        self.assertEqual(decide([run()], {1}, NOW)['action'], 'dispatch')

    def test_fresh_both_lanes_skip(self):
        self.assertEqual(decide([run(created='2026-12-12T20:00:00Z')], {1}, NOW)['reason'], 'both_lanes_recent')

    def test_running_or_queued_prevents_duplicate(self):
        for status in ('queued', 'in_progress', 'waiting', 'pending', 'requested'):
            self.assertEqual(decide([run(status=status, conclusion=None)], set(), NOW)['reason'], 'discovery_active')

    def test_recent_failure_waits_for_cooldown(self):
        self.assertEqual(decide([run(created='2026-12-12T23:30:00Z', conclusion='failure')], set(), NOW)['reason'], 'retry_cooldown')

    def test_failure_does_not_refresh_success(self):
        self.assertEqual(decide([run(conclusion='failure')], set(), NOW)['action'], 'dispatch')

    def test_other_branch_does_not_mask_gap(self):
        self.assertEqual(decide([run(created='2026-12-12T23:59:00Z', branch='test')], {1}, NOW)['action'], 'dispatch')

    def test_one_lane_success_does_not_hide_missing_lane(self):
        self.assertEqual(decide([run(created='2026-12-12T22:00:00Z')], set(), NOW)['action'], 'dispatch')

    def test_artifact_pair_is_required_and_expired_artifacts_ignored(self):
        for artifacts, expected in (([{'name':'news-monitor-urgent'}], 'dispatch'),
                                    ([{'name':'news-monitor-urgent'},{'name':'news-monitor-routine'}], 'skip'),
                                    ([{'name':'news-monitor-urgent'},{'name':'news-monitor-routine','expired':True}], 'dispatch')):
            with patch('pipeline.discovery_watchdog.api', side_effect=[{'workflow_runs':[run(created='2026-12-12T22:00:00Z')]},{'artifacts':artifacts}]):
                self.assertEqual(check('owner/repo', NOW)['action'], expected)

    def test_api_error_is_not_reported_healthy(self):
        with patch('pipeline.discovery_watchdog.api', side_effect=RuntimeError('unavailable')):
            with self.assertRaises(RuntimeError):
                check('owner/repo', NOW)


if __name__ == '__main__':
    unittest.main()
