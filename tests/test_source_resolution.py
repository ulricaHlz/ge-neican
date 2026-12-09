import copy
import unittest
from pipeline.lead_queue import import_chat_messages, build_queue, short_summary

NOW='2026-12-09T03:00:00+00:00'

class SourceResolutionTests(unittest.TestCase):
    def missing(self, title='Canada defence roadmap', mid='news-1'):
        text=f'## {title}\nA reported policy announcement.\n来源：加拿大政府。citeturn123search1'
        rows=import_chat_messages('source-chat',[dict(type='agentMessage',id=mid,text=text)],[],NOW)
        self.assertEqual(len(rows),1,'Named/cited news must remain a traceable candidate without a URL')
        return rows[0]

    def test_numbered_edition_retains_citation_only_story_and_excludes_overview(self):
        body='# 五洲日报\n## 一、亚洲\n**01｜贸易公告**\n具体报道。\n来源：通讯社。citeturn11search0\n## 二、欧洲\n**01｜选举结果**\n[原文](https://example.com/election)\n## 六、综合观察\n[背景](https://example.com/background)'
        rows=import_chat_messages('chat',[dict(type='agentMessage',id='real-message',text=body)],[],NOW)
        self.assertEqual(len(rows),2)
        pending=rows[0]
        self.assertEqual(pending['source_urls'],[])
        self.assertEqual(pending['source_resolution'],'required')
        self.assertIn('通讯社',pending['reported_sources'])
        self.assertIn('turn11search0',pending['unresolved_citations'])
        self.assertEqual(pending['origin_message_id'],'real-message')
        self.assertNotIn('background',str(rows))
        self.assertEqual(import_chat_messages('chat',[dict(type='agentMessage',id='real-message',text=body)],[x['lead_id'] for x in rows],NOW),[])

    def test_source_less_news_is_queued_without_merging_or_approval(self):
        a=self.missing();b=self.missing('Chile critical minerals','news-2')
        q=build_queue([], [a,b],[],[],NOW)
        self.assertEqual(len(q['entries']),2)
        self.assertEqual(len({e['lead_id'] for e in q['entries']}),2)
        for e in q['entries']:
            self.assertEqual(e['status'],'pending')
            self.assertEqual(e['source_resolution'],'required')
            self.assertEqual(e['verification'],'pending')
            self.assertEqual(e['urls'],[])

    def test_real_url_resolution_keeps_identity_and_does_not_approve(self):
        original=self.missing();before=build_queue([], [original],[],[],NOW)['entries'][0]
        resolved=copy.deepcopy(original);resolved['source_urls']=[dict(url='https://www.canada.ca/en/news/roadmap.html')]
        resolved['source_resolution']='url_available'
        q=build_queue([], [original,resolved],[],[],NOW)
        self.assertEqual(len(q['entries']),1)
        after=q['entries'][0]
        self.assertEqual(before['lead_id'],after['lead_id'])
        self.assertEqual(after['source_resolution'],'url_available')
        self.assertEqual(len(after['versions']),2)
        self.assertEqual(after['verification'],'pending')
        self.assertEqual(after['status'],'pending')

    def test_summary_reserves_slots_for_resolution_without_growing(self):
        leads=[self.missing('Unlinked item '+str(i),str(i)) for i in range(5)]
        candidates=[dict(candidate_id='d'+str(i),title='Sanctions '+str(i),url='https://example.com/'+str(i),first_seen_at=NOW) for i in range(40)]
        s=short_summary(build_queue(candidates,leads,[],[],NOW),20)
        self.assertEqual(len(s['items']),20)
        self.assertEqual(len(s['source_resolution_ids']),3)
        self.assertTrue(set(s['source_resolution_ids']) <= {x['lead_id'] for x in s['items']})
        self.assertEqual(len({x['lead_id'] for x in s['items']}),20)
        self.assertTrue(s['backlog_rotation_ids'])

    def test_unattributed_or_user_text_does_not_become_source_free_news(self):
        rows=import_chat_messages('chat',[dict(type='userMessage',id='u',text='## 发这条\n来源：某政府'),dict(type='agentMessage',id='a',text='## 工作计划\n下一步部署，没有来源。')],[],NOW)
        self.assertEqual(rows,[])
        noise=[dict(lead_id='not-provenanced',title='No source',source_urls=[])]
        self.assertEqual(build_queue([],noise,[],[],NOW)['entries'],[])

    def test_explicit_rejection_removes_unlinked_item_from_actionable_summary(self):
        item=self.missing();entry=build_queue([], [item],[],[],NOW)['entries'][0]
        d=dict(decision='rejected',reviewed_at=NOW,lead_versions=entry['versions'],reason='No material news')
        q=build_queue([], [item],[d],[],NOW)
        self.assertEqual(q['entries'][0]['status'],'processed')
        self.assertEqual(short_summary(q)['source_resolution_ids'],[])

if __name__=='__main__':unittest.main()

