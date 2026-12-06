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
    def test_typed_relation_is_emitted(self):
        articles=[{'id':'a'},{'id':'b'}]
        decisions=[
            dict(event_id='e1',article_ids=['a'],reviewed_by='fixture',rationale='first event',event_relations=[{'target_event_id':'e2','type':'response','evidence_level':'source_supported','rationale':'official response to e2'}]),
            dict(event_id='e2',article_ids=['b'],reviewed_by='fixture',rationale='second event'),
        ]
        graph=build(articles,decisions)
        self.assertEqual(graph['event_relations'],[{'source_event_id':'e1','target_event_id':'e2','type':'response','evidence_level':'source_supported','rationale':'official response to e2'}])
    def test_relation_target_and_type_are_validated(self):
        base=dict(event_id='e1',article_ids=['a'],reviewed_by='fixture',rationale='event')
        with self.assertRaisesRegex(ValueError,'unknown relation target'):
            build([{'id':'a'}],[dict(base,event_relations=[{'target_event_id':'missing','type':'context','evidence_level':'editorial_association','rationale':'context'}])])
        decisions=[dict(base,event_relations=[{'target_event_id':'e2','type':'similar','evidence_level':'editorial_association','rationale':'similar'}]),dict(event_id='e2',article_ids=['b'],reviewed_by='fixture',rationale='event')]
        with self.assertRaisesRegex(ValueError,'unsupported relation type'):
            build([{'id':'a'},{'id':'b'}],decisions)
    def test_causal_relation_requires_claim_level_evidence(self):
        decisions=[dict(event_id='e1',article_ids=['a'],reviewed_by='fixture',rationale='event',event_relations=[{'target_event_id':'e2','type':'causes','evidence_level':'source_supported','rationale':'claimed cause'}]),dict(event_id='e2',article_ids=['b'],reviewed_by='fixture',rationale='event')]
        with self.assertRaisesRegex(ValueError,'causal relation requires claim-level evidence'):
            build([{'id':'a'},{'id':'b'}],decisions)
        decisions[0]['event_relations'][0]['evidence_level']='claim_level_evidence'
        with self.assertRaisesRegex(ValueError,'causal relation requires claim-level evidence'):
            build([{'id':'a'},{'id':'b'}],decisions)
