import copy,json
from pathlib import Path
import unittest
from unittest.mock import patch
from pipeline.auto_editor import attributed_report_errors


class MilitaryStatementTests(unittest.TestCase):
    def test_only_explicitly_attributed_unconfirmed_statement_is_eligible(self):
        url='https://aa.com.tr/en/middle-east/report/4151182'
        item=dict(title='阿纳多卢报道：联军称拦截导弹',verification='B',uncertainty='本轮未独立证实拦截结果。',
                  independently_verified=False,sources=[dict(url=url)],editorial_review=dict(
                  attribution='阿纳多卢',claim_status='attributed_report',claim_type='military_statement',
                  source_checks=[dict(url=url,read_status='read',supports_claim=True,original_origin='联军声明（阿纳多卢报道）',source_kind='news_media')]))
        policy=dict(attributed_report_types=['military_statement'],newsroom_hosts=['aa.com.tr'])
        with patch.object(Path,'read_text',return_value=json.dumps(policy)):
            self.assertEqual(attributed_report_errors(item),[])
            missing=copy.deepcopy(item);missing.pop('independently_verified')
            self.assertTrue(attributed_report_errors(missing))
            confirmed=copy.deepcopy(item);confirmed['independently_verified']=True
            self.assertTrue(attributed_report_errors(confirmed))
            no_uncertainty=copy.deepcopy(item);no_uncertainty['uncertainty']=''
            self.assertTrue(attributed_report_errors(no_uncertainty))
