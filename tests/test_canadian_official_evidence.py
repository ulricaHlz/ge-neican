import copy
import unittest
from pipeline.auto_editor import attributed_report_errors


class CanadianOfficialEvidenceTests(unittest.TestCase):
    def test_canadian_government_readout_is_eligible_but_lookalike_is_not(self):
        url = 'https://www.pm.gc.ca/en/news/readouts/2026/12/07/meeting'
        item = dict(verification='B', title='加拿大总理办公室：会议安排', sources=[dict(url=url)],
                    editorial_review=dict(claim_status='attributed_report',
                    claim_type='diplomatic_statement', attribution='加拿大总理办公室',
                    source_checks=[dict(url=url, read_status='read', supports_claim=True,
                    original_origin='加拿大总理办公室', source_kind='official')]))
        self.assertEqual(attributed_report_errors(item), [])
        fake = copy.deepcopy(item)
        fake_url = url.replace('www.pm.gc.ca', 'pm.gc.ca.attacker.example')
        fake['sources'][0]['url'] = fake_url
        fake['editorial_review']['source_checks'][0]['url'] = fake_url
        self.assertTrue(attributed_report_errors(fake))
        unread = copy.deepcopy(item)
        unread['editorial_review']['source_checks'][0]['read_status'] = 'failed'
        self.assertTrue(attributed_report_errors(unread))
