import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipeline'))
from publisher import validate
class GateTests(unittest.TestCase):
    def test_raw_rejected(self): self.assertTrue(validate({'title':'raw'}))
    def test_reviewed(self):
        n=dict(event_id='test',title='fixture',time='2026-01-01',facts='fixture',category='政治',region='亚洲',verification='B',importance_score=80,reviewed_by='test',evidence_notes='fixture',sources=[{'url':'https://example.com/article'},{'url':'https://example.org/article'}])
        self.assertEqual(validate(n),[])
        n['verification']='C';self.assertIn('attribution required',validate(n))
    def test_two_axis_score_is_accepted_but_does_not_replace_verification(self):
        n=dict(event_id='test',title='fixture',time='2026-01-01',facts='fixture',category='政治',region='亚洲',verification='B',immediate_score=70,longitudinal_score=75,display_level='A',reviewed_by='test',evidence_notes='fixture',sources=[{'url':'https://example.com/article'},{'url':'https://example.org/article'}])
        self.assertEqual(validate(n),[])
        n['verification']='pending'
        self.assertIn('unverified',validate(n))
        n['verification']='B';n['display_level']='C'
        self.assertIn('display level does not match scores',validate(n))
if __name__=='__main__':unittest.main()
