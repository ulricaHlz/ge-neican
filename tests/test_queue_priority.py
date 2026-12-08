import unittest
from datetime import datetime, timedelta

from pipeline.lead_queue import build_queue, short_summary

NOW = '2026-12-08T12:00:00+00:00'


class QueuePriorityTests(unittest.TestCase):
    def lead(self, number, title='Routine visit', at=NOW):
        return dict(lead_id=str(number), title=title, imported_at=at,
                    source_urls=[{'url': f'https://example.com/{number}'}])

    def test_material_new_development_precedes_routine_and_old_breaking(self):
        leads = [self.lead(i) for i in range(40)]
        leads += [self.lead('old', '空袭后续', '2026-12-01T12:00:00+00:00'),
                  self.lead('new', '巴基斯坦确认空袭阿富汗')]
        queue = build_queue([], leads, [], [], NOW)
        self.assertEqual(queue['entries'][0]['title'], '巴基斯坦确认空袭阿富汗')
        self.assertEqual(queue['entries'][0]['priority_reason'], 'material_development_hint')
        self.assertEqual(short_summary(queue)['items'][0]['title'], '巴基斯坦确认空袭阿富汗')
        self.assertTrue(all(e['verification'] == 'pending' for e in queue['entries']))

    def test_old_pending_items_rotate_while_new_priority_keeps_space(self):
        leads = [self.lead(i, at='2026-12-01T00:00:00+00:00') for i in range(21)]
        leads += [self.lead('urgent', '液化天然气运输船遇袭')]
        seen = set()
        for cycle in range(11):
            at = (datetime.fromisoformat(NOW) + timedelta(hours=4 * cycle)).isoformat()
            summary = short_summary(build_queue([], leads, [], [], at), limit=6)
            self.assertEqual(len(summary['items']), 6)
            self.assertEqual(summary['items'][0]['title'], '液化天然气运输船遇袭')
            self.assertGreater(len(summary['backlog_rotation_ids']), 0)
            seen.update(e['lead_id'] for e in summary['items'])
            self.assertEqual(len({e['lead_id'] for e in summary['items']}), 6)
        self.assertEqual(len(seen), 22)

    def test_repeat_refresh_same_cycle_is_stable_and_not_yet_due_stays_out(self):
        leads = [self.lead(i) for i in range(25)]
        q = build_queue([], leads, [], [], NOW)
        held = dict(decision='held', reviewed_at=NOW, reason='Original missing',
                    lead_versions=q['entries'][0]['versions'])
        q = build_queue([], leads, [held], [], NOW)
        a = short_summary(q, limit=5)
        b = short_summary(q, limit=5)
        self.assertEqual(a, b)
        self.assertTrue(all(e['status'] != 'held' for e in a['items']))
        self.assertEqual(a['remaining_actionable'], 19)

    def test_primary_breaking_title_is_retained_without_changing_identity(self):
        from pipeline.lead_queue import import_chat_messages
        text = '# 【重大突发快讯｜非日报】巴基斯坦确认空袭阿富汗\n\n## 一、最新进展\n内容。\n## 三、为什么重要\n[来源](https://example.com/article)'
        rows = import_chat_messages('chat', [{'type': 'agentMessage', 'id': 'real-id', 'text': text}], [], NOW)
        self.assertEqual(rows[0]['title'], '巴基斯坦确认空袭阿富汗')
        self.assertEqual(import_chat_messages('chat', [{'type': 'agentMessage', 'id': 'real-id', 'text': text}], [rows[0]['lead_id']], NOW), [])


if __name__ == '__main__':
    unittest.main()
