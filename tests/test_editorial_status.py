from datetime import datetime
import unittest
from pipeline.editorial_status import build_status, daily_coverage

NOW='2026-12-08T03:10:00+00:00'

def decision(key='old',at='2026-12-06T20:00:00+08:00',state='held',**extra):
    return dict(lead_id=key,title=key,decision=state,reviewed_at=at,reason='Need actual source',**extra)


class EditorialStatusTests(unittest.TestCase):
    def test_legacy_hold_is_due_without_any_candidate(self):
        result=build_status([decision()],[],[],{},NOW)
        self.assertEqual(result['counts']['open'],1)
        self.assertEqual(result['counts']['due'],1)
        self.assertEqual(result['due_items'][0]['reason'],'Need actual source')

    def test_approval_closes_only_after_real_publication_receipt(self):
        rows=[decision(),decision('event',at='2026-12-08T02:00:00Z',state='approved',candidate_ids=['old'])]
        public=[dict(event_id='event',region='亚洲')]
        self.assertEqual(build_status(rows,public,[],{},NOW)['counts']['open'],1)
        receipts=[dict(event_id='event',candidate_ids=['old'],reviewed_at='2026-12-08T02:00:00Z',stored_at='2026-12-08T02:01:00Z')]
        self.assertEqual(build_status(rows,public,receipts,{},NOW)['counts']['open'],0)

    def test_legacy_resolution_requires_public_record_and_reopens_new_hold(self):
        links={'aliases':{'old-alias':'old'},'resolutions':[dict(lead_ids=['old'],event_id='event',resolved_at='2026-12-08T02:00:00Z',reason='Matched current public claim')]}
        rows=[decision(),decision('old-alias')]
        public=[dict(event_id='event')]
        self.assertEqual(build_status(rows,[],[],links,NOW)['counts']['open'],1)
        self.assertEqual(build_status(rows,public,[],links,NOW)['counts']['open'],0)
        rows.append(decision(at='2026-12-08T02:30:00Z'))
        self.assertEqual(build_status(rows,public,[],links,NOW)['counts']['open'],1)

    def test_rejected_decision_and_timezones_use_actual_instant(self):
        rows=[decision(at='2026-12-08T10:00:00+08:00'),decision(at='2026-12-08T02:01:00Z',state='rejected')]
        self.assertEqual(build_status(rows,[],[],{},NOW)['counts']['open'],0)

    def test_changed_version_is_not_closed_by_older_approval(self):
        rows=[decision(lead_versions=['new']),decision('event',at='2026-12-08T02:00:00Z',state='approved',candidate_ids=['old'],lead_versions=['old-version'])]
        receipts=[dict(event_id='event',candidate_ids=['old'],lead_versions=['old-version'],reviewed_at='2026-12-08T02:00:00Z',stored_at='2026-12-08T02:01:00Z')]
        self.assertEqual(build_status(rows,[dict(event_id='event')],receipts,{},NOW)['counts']['open'],1)

    def test_merged_event_preserves_actual_old_publication_receipt(self):
        links={'aliases':{'old-event':'canonical-event'}}
        rows=[decision('old-event')]
        receipts=[dict(event_id='old-event',reviewed_at='2026-12-08T02:00:00Z',stored_at='2026-12-08T02:01:00Z')]
        result=build_status(rows,[dict(event_id='canonical-event')],receipts,links,NOW)
        self.assertEqual(result['counts']['open'],0)

    def test_summary_is_bounded_and_orders_overdue_first(self):
        rows=[decision(str(i)) for i in range(30)]
        result=build_status(rows,[],[],{},NOW,limit=8)
        self.assertEqual(result['counts']['open'],30)
        self.assertEqual(len(result['due_items']),8)
        self.assertEqual(result['remaining_due'],22)

    def test_daily_counts_do_not_reset_dates_or_count_updates_twice(self):
        rows=[dict(event_id='a',region='亚洲',time='2026-12-07',published_at='2026-12-07T16:05:00Z',updates=[dict(at='2026-12-08T02:00:00Z',kind='substantive_update')]),
              dict(event_id='b',region='亚洲',time='2026-11-01',published_at='2026-12-08T01:00:00Z'),
              dict(event_id='c',region='欧洲',time='2026-12-07',published_at='2026-12-07T10:00:00Z',updates=[dict(at='2026-12-08T01:00:00Z',kind='substantive_update'),dict(at='2026-12-08T01:30:00Z',kind='substantive_update')])]
        report=daily_coverage(rows,NOW,minimum=5,target=10)
        asia=report['regions']['亚洲'];europe=report['regions']['欧洲']
        self.assertEqual(asia['new_publications'],2)
        self.assertEqual(asia['recent_new_events'],1)
        self.assertEqual(asia['older_backfills'],1)
        self.assertEqual(asia['minimum_gap'],4)
        self.assertEqual(europe['updated_events'],1)
        self.assertEqual(europe['recent_new_events'],0)
        self.assertEqual(rows[0]['time'],'2026-12-07')

    def test_legacy_naive_timestamps_are_unknown_not_invented(self):
        rows=[dict(event_id='legacy',region='亚洲',time='2026-12-07',published_at='2026-12-08T01:00:00',updates=[dict(at='2026-12-08T02:00:00',kind='substantive_update')])]
        report=daily_coverage(rows,NOW)
        self.assertEqual(report['unknown_first_publication_count'],1)
        self.assertEqual(report['unknown_update_time_count'],1)
        self.assertEqual(report['regions']['亚洲']['recent_new_events'],0)
