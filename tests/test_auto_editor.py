import copy
import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from pipeline.auto_editor import validate_automated_review
from pipeline.publisher import validate
from pipeline.editorial_intake import ingest_directory
from pipeline.reviewed_publish import publish_directory


class AutoEditorTests(unittest.TestCase):
    def test_registered_defence_ministry_domain_is_exact_and_not_a_suffix_spoof(self):
        item = self.attributed_item()
        for host, accepted in [('www.defensie.nl', True), ('defensie.nl.evil.test', False)]:
            url='https://' + host + '/nieuws/specific-announcement'
            item['sources']=[{'name':'荷兰国防部','url':url}]
            item['editorial_review']['source_checks'][0].update(url=url,source_kind='official',original_origin='Netherlands Ministry of Defence')
            self.assertEqual(not validate_automated_review(self.bundle,item),accepted)

    def test_qatar_official_document_host_and_spoof(self):
        item = self.attributed_item()
        for host, accepted in [('www.diwan.gov.qa', True), ('diwan.gov.qa.evil.test', False)]:
            url = 'https://' + host + '/en/briefing-room/specific-meeting'
            item['sources'] = [{'name': '卡塔尔埃米尔办公室', 'url': url}]
            item['editorial_review']['source_checks'][0].update(url=url, source_kind='official', original_origin='Amiri Diwan')
            self.assertEqual(not validate_automated_review(self.bundle, item), accepted)

    def test_registered_primary_research_report_can_be_attributed(self):
        item = self.attributed_item()
        item.update(title='据IW报告：经济增长预测', facts='据IW报告，经济增长率预计为1%。')
        review = item['editorial_review']
        review.update(claim_type='research_report', attribution='据IW报告')
        for host, accepted in [('www.iwkoeln.de', True), ('iwkoeln.de.evil.test', False)]:
            url = 'https://' + host + '/presse/specific-forecast.html'
            item['sources'] = [{'name': 'IW研究原文', 'url': url}]
            review['source_checks'][0].update(url=url, original_origin='IW研究组', source_kind='research')
            with self.subTest(host=host):
                self.assertEqual(not validate_automated_review(self.bundle, item), accepted)

    def attributed_item(self):
        item = copy.deepcopy(self.item)
        url = 'https://english.news.cn/20261207/specific-court-report/c.html'
        item.update(event_id='test-court', title='据新华社报道：某案作出裁决',
                    facts='据新华社报道，法院就该案作出裁决。', time='2026-12-07',
                    region='大洋洲', category='政治', verification='B', importance_score=70,
                    reviewed_by='自动模型编辑', evidence_notes='实际阅读具体报道，仅发布报道支持的裁决结果。',
                    sources=[{'name': '新华社', 'url': url}])
        review = item['editorial_review']
        review.update(claim_status='attributed_report', claim_type='court_outcome', attribution='据新华社报道')
        review['source_checks'] = [dict(url=url, original_origin='新华社法院报道', source_kind='news_media',
                                       read_status='read', read_at='2026-12-06T10:00:00+00:00', supports_claim=True)]
        return item

    def test_attributed_court_report_does_not_require_judgment_or_second_outlet(self):
        item = self.attributed_item()
        self.assertEqual(validate_automated_review(self.bundle, item), [])
        self.assertEqual(validate(item), [])

    def test_attributed_report_passes_real_intake_and_publisher_without_losing_attribution(self):
        with TemporaryDirectory() as temporary:
            data = Path(temporary)
            inbox = data / 'editorial-inbox'
            inbox.mkdir()
            (data / 'index.json').write_text('[]', encoding='utf-8')
            run = dict(run_id='fixture-attributed', reviewed_by='自动模型编辑',
                       reviewed_at='2026-12-07T11:00:00+00:00', approved=[self.attributed_item()],
                       held=[], rejected=[], coverage_notes='test fixture, never submitted')
            (inbox / 'test.json').write_text(json.dumps(run), encoding='utf-8')
            now = '2026-12-07T12:00:00+00:00'
            self.assertEqual(ingest_directory(data, inbox, now, apply=True)['approved'], 1)
            self.assertEqual(publish_directory(data, data / 'reviewed', now, apply=True)['added'], 1)
            row = json.loads((data / '2026-12-07.json').read_text(encoding='utf-8'))['items'][0]
            self.assertIn('据新华社报道', row['facts'])
            self.assertEqual(row['editorial_review']['claim_status'], 'attributed_report')
            self.assertEqual(row['verification'], 'B')

    def test_attributed_report_must_show_attribution_in_public_text(self):
        item = self.attributed_item()
        item['title'] = '某案作出裁决'
        item['facts'] = '法院就该案作出裁决。'
        self.assertTrue(validate_automated_review(self.bundle, item))
        self.assertTrue(validate(item))

    def test_single_report_does_not_become_confirmed_or_military_proof(self):
        for change in [{'claim_status': 'confirmed'}, {'claim_type': 'military_result'}]:
            item = self.attributed_item()
            item['editorial_review'].update(change)
            self.assertTrue(validate_automated_review(self.bundle, item))
        item = self.attributed_item()
        item['verification'] = 'A'
        self.assertTrue(validate_automated_review(self.bundle, item))

    def test_trusted_outlet_suffix_spoof_and_blocked_read_are_rejected(self):
        for host in ['english.news.cn.evil.test', 'notnews.cn']:
            item = self.attributed_item()
            url = 'https://' + host + '/report.html'
            item['sources'][0]['url'] = item['editorial_review']['source_checks'][0]['url'] = url
            self.assertTrue(validate_automated_review(self.bundle, item))
            self.assertTrue(validate(item))
        item = self.attributed_item()
        item['editorial_review']['source_checks'][0]['read_status'] = 'blocked'
        self.assertTrue(validate_automated_review(self.bundle, item))

    def test_trusted_outlet_label_cannot_make_unknown_domain_trusted(self):
        item = self.attributed_item()
        url = 'https://unregistered.example/report.html'
        item['sources'][0]['url'] = item['editorial_review']['source_checks'][0]['url'] = url
        self.assertTrue(validate_automated_review(self.bundle, item))

    def test_single_official_notice_can_be_attributed_without_media_copy(self):
        item = self.attributed_item()
        url = 'https://www.mofa.go.jp/press/release/notice.html'
        item.update(title='据日本外务省公告：将举行会谈', facts='据日本外务省公告，将举行会谈。')
        item['sources'] = [{'name': '日本外务省', 'url': url}]
        review = item['editorial_review']
        review.update(claim_type='diplomatic_statement', attribution='据日本外务省公告')
        review['source_checks'][0].update(url=url, source_kind='official', original_origin='日本外务省')
        self.assertEqual(validate_automated_review(self.bundle, item), [])
        self.assertEqual(validate(item), [])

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
