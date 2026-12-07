import copy
import unittest
from pipeline.auto_editor import validate_automated_review


class AutoEditorTests(unittest.TestCase):
    def setUp(self):
        self.bundle = {'editor_mode': 'automated', 'reviewed_at': '2026-12-06T11:00:00+00:00'}
        self.item = {'sources': [{'url': 'https://example.com/a'}, {'url': 'https://example.org/b'}],
                     'editorial_review': {'value_rationale': 'A concrete cross-border policy change',
                        'material_uncertainty': False, 'claim_status': 'confirmed', 'claim_type': 'reported_event',
                        'source_checks': [
                            {'url': 'https://example.com/a', 'original_origin': 'Original newsroom A',
                             'read_status': 'read', 'read_at': '2026-12-06T10:00:00+00:00', 'supports_claim': True},
                            {'url': 'https://example.org/b', 'original_origin': 'Original newsroom B',
                             'read_status': 'read', 'read_at': '2026-12-06T10:30:00+00:00', 'supports_claim': True}]}}

    def test_explicit_read_evidence_and_independent_origins_are_required(self):
        self.assertEqual(validate_automated_review(self.bundle, self.item), [])
        self.item['editorial_review']['source_checks'][1]['original_origin'] = 'Original newsroom A'
        self.assertTrue(validate_automated_review(self.bundle, self.item))
        self.item['editorial_review']['material_uncertainty'] = True
        self.assertTrue(validate_automated_review(self.bundle, self.item))

    def test_failed_reads_and_missing_review_are_not_approvals(self):
        self.item['editorial_review']['source_checks'][0]['read_status'] = 'blocked'
        self.assertTrue(validate_automated_review(self.bundle, self.item))
        self.item.pop('editorial_review')
        self.assertTrue(validate_automated_review(self.bundle, self.item))

    def test_an_announcement_exception_requires_an_actual_official_page(self):
        review = self.item['editorial_review']
        review.update(claim_status='official_announcement', claim_type='policy_announcement')
        self.assertTrue(validate_automated_review(self.bundle, self.item))
        self.item['sources'][0]['url'] = 'https://www.mofa.go.jp/press/release/notice.html'
        review['source_checks'][0].update(url=self.item['sources'][0]['url'], source_kind='official')
        self.assertEqual(validate_automated_review(self.bundle, self.item), [])
        review['claim_type'] = 'reported_event'
        self.assertTrue(validate_automated_review(self.bundle, self.item))

    def test_new_zealand_policy_notice_is_official_but_not_a_military_confirmation(self):
        review = self.item['editorial_review']
        review.update(claim_status='official_announcement', claim_type='policy_announcement')
        original = 'https://www.beehive.govt.nz/release/policy-notice'
        self.item['sources'][0]['url'] = original
        check = review['source_checks'][0]
        check.update(url=original, source_kind='official')
        self.assertEqual(validate_automated_review(self.bundle, self.item), [])
        spoof = 'https://www.beehive.govt.nz.evil.test/release/policy-notice'
        self.item['sources'][0]['url'] = check['url'] = spoof
        self.assertTrue(validate_automated_review(self.bundle, self.item))
        self.item['sources'][0]['url'] = check['url'] = original
        review['claim_type'] = 'military_result'
        self.assertTrue(validate_automated_review(self.bundle, self.item))

    def test_french_official_statement_requires_real_gouv_fr_host(self):
        review = self.item['editorial_review']
        review.update(claim_status='official_announcement', claim_type='diplomatic_statement')
        check = review['source_checks'][0]
        original = 'https://www.diplomatie.gouv.fr/en/statement'
        self.item['sources'][0]['url'] = original
        check.update(url=original, source_kind='official')
        self.assertEqual(validate_automated_review(self.bundle, self.item), [])
        spoof = 'https://www.diplomatie.gouv.fr.evil.test/en/statement'
        self.item['sources'][0]['url'] = check['url'] = spoof
        self.assertTrue(validate_automated_review(self.bundle, self.item))
        self.item['sources'][0]['url'] = check['url'] = original
        review['claim_type'] = 'military_result'
        self.assertTrue(validate_automated_review(self.bundle, self.item))

    def test_vietnam_government_newspaper_is_an_exact_official_host(self):
        review = self.item['editorial_review']
        review.update(claim_status='official_announcement', claim_type='signed_document')
        check = review['source_checks'][0]
        for host, accepted in [('baochinhphu.vn', True), ('en.baochinhphu.vn', True),
                               ('baochinhphu.vn.evil.test', False), ('notbaochinhphu.vn', False)]:
            url = 'https://' + host + '/specific-action-plan.htm'
            self.item['sources'][0]['url'] = check['url'] = url
            check['source_kind'] = 'official'
            with self.subTest(host=host):
                self.assertEqual(not validate_automated_review(self.bundle, self.item), accepted)
