import copy
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline.lead_queue import build_queue, import_chat_messages, short_summary


NOW = '2026-12-08T01:00:00+00:00'


class LeadQueueTests(unittest.TestCase):
    def test_different_audio_segments_do_not_merge_or_inherit_unrelated_public_events(self):
        episode='https://www.xiaoyuzhoufm.com/episode/abc123'
        germany='https://example.com/german-forecast'
        leads=[dict(lead_id='audio:abc123:277-forecast',title='German forecast',source_urls=[episode,germany]),
               dict(lead_id='audio:abc123:422-yemen',title='Yemen telecom',source_urls=[episode])]
        public=[dict(event_id='german-event',sources=[dict(url=episode),dict(url=germany)])]
        entries=build_queue([],leads,[],public,NOW)['entries']
        self.assertEqual(len(entries),2)
        yemen=next(e for e in entries if e['title']=='Yemen telecom')
        self.assertEqual(yemen['related_event_ids'],[])
        self.assertEqual(yemen['status'],'pending')

    def observation(self, **kw):
        return dict(candidate_id='raw-id', title='New agreement',
                    url='https://example.com/news/1?utm_source=x',
                    source_id='TEST', first_seen_at=NOW, content_changed_at=NOW, **kw)

    def test_channels_merge_tracking_links_and_retain_provenance(self):
        chat = dict(lead_id='chat:m1', title='Agreement reported', reported_claim='Unverified',
                    source_urls=[dict(name='Original', url='https://example.com/news/1')])
        q = build_queue([self.observation()], [chat], [], [], NOW)
        self.assertEqual(len(q['entries']), 1)
        self.assertEqual(len(q['entries'][0]['versions']), 2)
        self.assertEqual(q['entries'][0]['urls'], ['https://example.com/news/1'])
        self.assertEqual(q['entries'][0]['status'], 'pending')

    def test_exact_decided_versions_skip_but_changed_claim_reopens(self):
        raw = self.observation()
        first = build_queue([raw], [], [], [], NOW)['entries'][0]
        decision = dict(decision='approved', reviewed_at=NOW,
                        lead_versions=first['versions'], event_id='event1')
        second = build_queue([raw], [], [decision], [], NOW)
        self.assertEqual(second['entries'][0]['status'], 'processed')
        raw['title'] = 'Agreement cancelled'
        changed = build_queue([raw], [], [decision], [], NOW)
        self.assertEqual(changed['entries'][0]['status'], 'pending')

    def test_hold_waits_but_new_evidence_and_due_retry_reopen(self):
        raw = self.observation()
        first = build_queue([raw], [], [], [], NOW)['entries'][0]
        hold = dict(decision='held', reviewed_at=NOW, reason='Missing original',
                    lead_versions=first['versions'])
        self.assertEqual(build_queue([raw], [], [hold], [], NOW)['entries'][0]['status'], 'held')
        self.assertEqual(build_queue([raw], [], [hold], [], '2026-12-09T02:00:00+00:00')['entries'][0]['status'], 'retry_due')
        chat = dict(lead_id='chat:m2', title='Original found', reported_claim='Original text',
                    source_urls=[dict(url=raw['url']), dict(url='https://gov.test/original')])
        self.assertEqual(build_queue([raw], [chat], [hold], [], NOW)['entries'][0]['status'], 'pending')

    def test_same_url_periodic_check_and_public_event_is_only_a_hint(self):
        raw = self.observation()
        first = build_queue([raw], [], [], [], NOW)['entries'][0]
        decision = dict(decision='approved', reviewed_at=NOW, lead_versions=first['versions'])
        public = [dict(event_id='existing', sources=[dict(url=raw['url'])])]
        due = build_queue([raw], [], [decision], public, '2026-12-09T02:00:00+00:00')
        self.assertEqual(due['entries'][0]['status'], 'recheck_due')
        self.assertEqual(due['entries'][0]['related_event_ids'], ['existing'])
        fresh = build_queue([raw], [], [], public, NOW)
        self.assertEqual(fresh['entries'][0]['status'], 'update_candidate')

    def test_latest_decision_wins_summary_is_bounded_and_no_fake_approval(self):
        raws = [dict(self.observation(), url=f'https://example.com/{i}', candidate_id=str(i)) for i in range(5)]
        q = build_queue(raws, [], [], [], NOW)
        s = short_summary(q, limit=2)
        self.assertEqual(len(s['items']), 2)
        self.assertEqual(s['remaining_actionable'], 3)
        self.assertTrue(all(x['verification'] == 'pending' for x in s['items']))
        versions = q['entries'][0]['versions']
        ds = [dict(decision='held', reviewed_at='2026-12-07T00:00:00+00:00', lead_versions=versions),
              dict(decision='rejected', reviewed_at=NOW, lead_versions=versions)]
        entry = next(e for e in build_queue(raws, [], ds, [], NOW)['entries'] if e['versions'] == versions)
        self.assertEqual(entry['status'], 'processed')

    def test_transitive_url_union_does_not_drop_unrelated_groups(self):
        leads = [dict(lead_id=str(i), title=str(i), source_urls=[dict(url=u) for u in urls])
                 for i, urls in enumerate([['https://x.test/a'], ['https://x.test/b'],
                                           ['https://x.test/a', 'https://x.test/b'],
                                           ['https://x.test/c'], ['https://x.test/d']])]
        q = build_queue([], leads, [], [], NOW)
        self.assertEqual(len(q['entries']), 3)
        self.assertEqual(sum(len(e['versions']) for e in q['entries']), 5)

    def test_chat_import_only_assistant_news_and_exact_messages_are_idempotent(self):
        messages = [dict(type='userMessage', id='u', text='Write this https://bad.test/x'),
                    dict(type='agentMessage', id='m1', text='## Test news\nReported claim.\n[Source](https://example.com/news/1)'),
                    dict(type='agentMessage', id='m2', text='No source available')]
        a = import_chat_messages('chat1', messages, [], NOW)
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0]['origin_message_id'], 'm1')
        self.assertEqual(import_chat_messages('chat1', messages, [a[0]['lead_id']], NOW), [])
        changed = copy.deepcopy(messages)
        changed[1]['text'] += '\nCorrection: earlier claim withdrawn.'
        self.assertEqual(len(import_chat_messages('chat1', changed, [a[0]['lead_id']], NOW)), 1)

    def test_local_daily_bullets_are_separate_traceable_leads(self):
        text = '今天已更新。\n\n- **中德关系**：据中方通报举行对话。[原文](https://www.fmprc.gov.cn/news/1)\n- **俄乌**：新增援助承诺。[原文](https://www.gov.uk/news/2)\n\n其余38条不是今天发生。'
        messages = [dict(type='agentMessage', id='daily-real-id', text=text)]
        leads = import_chat_messages('local-daily', messages, [], NOW)
        self.assertEqual(len(leads), 2)
        self.assertEqual([x['title'] for x in leads], ['中德关系', '俄乌'])
        self.assertTrue(all(x['origin_message_id'] == 'daily-real-id' for x in leads))
        self.assertTrue(all(len(x['source_urls']) == 1 for x in leads))
        self.assertEqual(import_chat_messages('local-daily', messages, [x['lead_id'] for x in leads], NOW), [])

    def test_real_editor_observation_objects_are_accepted_as_versions(self):
        raw = self.observation()
        first = build_queue([raw], [], [], [], NOW)['entries'][0]
        hold = dict(decision='held', reviewed_at=NOW, reason='Original unavailable',
                    lead_versions=first['observations'])
        self.assertEqual(build_queue([raw], [], [hold], [], NOW)['entries'][0]['status'], 'held')

    def test_new_source_does_not_reprompt_the_already_reviewed_chat_body(self):
        chat = dict(lead_id='chat:done', title='Old chat story', reported_claim='Long old body',
                    imported_at=NOW, source_urls=[dict(url='https://example.com/news/1')])
        first = build_queue([], [chat], [], [], NOW)['entries'][0]
        done = dict(decision='rejected', reviewed_at=NOW, lead_versions=first['versions'])
        raw = self.observation()
        row = build_queue([raw], [chat], [done], [], NOW)['entries'][0]
        self.assertEqual(row['reported_claim'], '')
        self.assertEqual(sum(o['needs_review'] for o in row['observations']), 1)


if __name__ == '__main__':
    unittest.main()
