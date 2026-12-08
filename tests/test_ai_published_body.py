import copy
import hashlib
import unittest
from pipeline.ai_feed import article_html


class PublishedBodyTests(unittest.TestCase):
    def test_preserves_hashed_authored_html_and_rejects_tampering(self):
        html='<h3>既有作者修订</h3><p>保留原文。</p>'
        record={'published_body':{'html':html,'sha256':hashlib.sha256(html.encode()).hexdigest(),
                                 'provenance':{'commit':'actual-reviewed-snapshot'}}}
        self.assertEqual(article_html(record),html)
        changed=copy.deepcopy(record);changed['published_body']['html']+='changed'
        with self.assertRaisesRegex(ValueError,'hash/provenance'):article_html(changed)

    def test_matching_hash_does_not_allow_active_or_unsafe_html(self):
        for html in ['<script>alert(1)</script>','<p onclick="alert(1)">bad</p>',
                     '<a href="javascript:alert(1)">bad</a>',
                     '<img src="https://example.com/tracker.png" />']:
            record={'published_body':{'html':html,'sha256':hashlib.sha256(html.encode()).hexdigest(),
                                     'provenance':{'commit':'snapshot'}}}
            with self.assertRaises(ValueError):article_html(record)
