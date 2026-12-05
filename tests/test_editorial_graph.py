import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipeline'))
from editorial_graph import build
class GraphTests(unittest.TestCase):
    def test_topic_keeps_distinct_events(self):
        a=[{'id':'a'},{'id':'b'},{'id':'c'}]
        e=[dict(event_id='e1',article_ids=['a','b'],topic_ids=['t'],reviewed_by='fixture',rationale='same meeting'),dict(event_id='e2',article_ids=['c'],topic_ids=['t'],reviewed_by='fixture',rationale='separate agreement')]
        g=build(a,e)
        self.assertEqual(len(g['events']),2)
        self.assertEqual(g['topics'][0]['event_ids'],['e1','e2'])
        self.assertEqual(g['unassigned_article_ids'],[])
    def test_overlap_rejected(self):
        e=dict(event_id='e1',article_ids=['a'],reviewed_by='fixture',rationale='test')
        with self.assertRaises(ValueError):build([{'id':'a'}],[e,dict(e,event_id='e2')])
