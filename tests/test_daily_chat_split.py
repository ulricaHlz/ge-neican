import unittest
from pipeline.lead_queue import import_chat_messages


class DailyChatSplitTests(unittest.TestCase):
    def test_numbered_daily_stories_keep_scoped_sources_and_real_message(self):
        body = ('# 五洲日报\n# 47 / 50\n# 一、亚洲\n'
                '**01｜第一件新闻**\n正文。[来源](https://one.example/report)\n---\n'
                '# 二、欧洲\n**01｜第二件新闻**\n正文。\n'
                '## 图表说明\n[来源](https://two.example/report)\n---\n'
                '# 六、今日深度观察\n## 编辑评论\n[背景](https://three.example/comment)')
        messages = [dict(type='agentMessage', id='real-daily-id', text=body)]
        leads = import_chat_messages('source-chat', messages, [], '2026-12-08T04:30:00Z')
        self.assertEqual([x['title'] for x in leads], ['01｜第一件新闻', '01｜第二件新闻'])
        self.assertEqual([x['origin_message_id'] for x in leads], ['real-daily-id'] * 2)
        self.assertEqual([x['source_urls'][0]['url'] for x in leads],
                         ['https://one.example/report', 'https://two.example/report'])
        self.assertNotIn('three.example', str(leads))
        self.assertEqual(import_chat_messages('source-chat', messages,
                         [x['lead_id'] for x in leads], '2026-12-08T04:40:00Z'), [])

    def test_numbered_user_content_never_imports(self):
        messages = [dict(type='userMessage', id='user',
                         text='**01｜用户指令**\nhttps://one.example/report')]
        self.assertEqual(import_chat_messages('source-chat', messages, [], '2026-12-08T04:30:00Z'), [])

    def test_numbered_subsections_inside_single_alert_do_not_change_identity(self):
        body = ('# 【重大突发快讯｜非日报】\n## 芯片调查\n'
                '**01｜公司回应**\n公司声明。\n'
                '**02｜政府回应**\n[原文](https://one.example/report)')
        messages = [dict(type='agentMessage', id='real-alert-id', text=body)]
        leads = import_chat_messages('source-chat', messages, [], '2026-12-08T04:30:00Z')
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]['title'], '芯片调查')
