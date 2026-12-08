import copy
import importlib.util
import json
from pathlib import Path
import unittest
import xml.etree.ElementTree as E

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('ai_feed',BASE/'pipeline/ai_feed.py');feed=importlib.util.module_from_spec(spec);spec.loader.exec_module(feed)

class AIFeedIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.data=json.loads((BASE/'data/ai/reports.json').read_text())
    def test_reviewed_source_matches_feed(self):
        self.assertEqual(feed.build(self.data),(BASE/'ai-feed.xml').read_bytes())
    def test_alias_source_links_do_not_overwrite_concepts(self):
        byid={r['guid']:r for r in self.data['items']}
        opd=byid['ai-intelligence:knowledge:opd'];grpo=byid['ai-intelligence:knowledge:grpo'];ravo=byid['https://arxiv.org/html/2612.00724']
        self.assertEqual(opd['link'],ravo['link'])
        self.assertNotEqual(opd['body'],ravo['body']);self.assertNotEqual(opd['body'],grpo['body'])
        self.assertTrue(opd['title'].removeprefix('【知识】').startswith('OPD：'))
        self.assertTrue(grpo['title'].removeprefix('【知识】').startswith('GRPO：'))
    def test_existing_subscription_identity(self):
        root=E.fromstring(feed.build(self.data));ch=root.find('channel')
        self.assertEqual(ch.find('{'+feed.ATOM+'}link').get('href'),feed.SELF)
        self.assertEqual(len(self.data['preserved_items']),25)
        self.assertEqual(len(root.findall('channel/item')),30+len(self.data.get('published_extensions',[])))

    def test_concurrent_published_extensions_are_checked_and_preserved(self):
        import hashlib
        d=copy.deepcopy(self.data)
        raw='<item><title>Retained event</title><link>https://example.com/news/1</link><guid isPermaLink="false">retained-event</guid><pubDate>Tue, 08 Dec 2026 00:00:00 GMT</pubDate><description>&lt;p&gt;Existing published body.&lt;/p&gt;</description></item>'
        extension=dict(xml=raw,sha256=hashlib.sha256(raw.encode()).hexdigest(),provenance='Previously published concurrent writer')
        d['published_extensions']=[extension]
        self.assertIn(b'retained-event',feed.build(d))
        d['published_extensions'][0]['xml']=raw.replace('Existing','Altered')
        with self.assertRaisesRegex(ValueError,'extension hash'):feed.build(d)

    def test_concurrent_extension_cannot_duplicate_reviewed_identity(self):
        import hashlib
        d=copy.deepcopy(self.data)
        raw='<item><title>Duplicate</title><link>https://example.com/news/1</link><guid>'+d['items'][0]['guid']+'</guid><pubDate>Tue, 08 Dec 2026 00:00:00 GMT</pubDate><description>Existing body</description></item>'
        d['published_extensions']=[dict(xml=raw,sha256=hashlib.sha256(raw.encode()).hexdigest(),provenance='Existing writer')]
        with self.assertRaisesRegex(ValueError,'Duplicate GUID'):feed.build(d)
    def test_duplicate_guids_are_rejected(self):
        d=copy.deepcopy(self.data);d['items'][1]['guid']=d['items'][0]['guid']
        with self.assertRaisesRegex(ValueError,'Duplicate GUID'):feed.build(d)
    def test_duplicate_bodies_are_rejected(self):
        d=copy.deepcopy(self.data);d['items'][1]['body']=d['items'][0]['body']
        with self.assertRaisesRegex(ValueError,'Duplicate article body'):feed.build(d)
    def test_old_publication_dates_cannot_be_reset(self):
        d=copy.deepcopy(self.data);d['items'][0]['pubDate']='Tue, 08 Dec 2026 00:00:00 GMT'
        with self.assertRaisesRegex(ValueError,'Stable metadata'):feed.build(d)
    def test_xml_html_round_trip(self):
        root=E.fromstring(feed.build(self.data))
        for item in root.findall('channel/item'):
            body=item.findtext('description');self.assertIn('<h3>',body)
            self.assertEqual(body,item.findtext('{'+feed.CONTENT+'}encoded'))
            # The authored HTML subset must itself remain well-formed.
            E.fromstring('<article>'+body+'</article>')
    def test_unsafe_html_stays_text(self):
        self.assertEqual(feed.render_markdown('<script>alert(1)</script>'),'<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>')
    def test_table_structure_is_preserved(self):
        table=feed.render_markdown('| A | B |\n| --- | --- |\n| 1 | 2 |')
        self.assertIn('<th>A</th>',table);self.assertIn('<td>2</td>',table)
    def test_formulas_have_text_even_without_images(self):
        seen=0
        for record in self.data['items']:
            body=feed.article_html(record)
            self.assertNotIn(':::formula',body)
            for formula in record.get('formulas',[]):
                seen+=1
                self.assertIn('文字版：',body)
                self.assertIn(formula['fallback'],body)
                self.assertTrue((BASE/formula['image_path']).is_file())
                self.assertIn('max-width:100%;height:auto',body)
        self.assertGreaterEqual(seen,12)
    def test_undefined_formula_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'Undefined formula'):
            feed.render_markdown(':::formula missing')
    def test_formula_cannot_embed_arbitrary_remote_image(self):
        record=next(r for r in self.data['items'] if r.get('formulas'))
        f=copy.deepcopy(record['formulas'][0]);f['image_url']='https://example.com/image.png'
        with self.assertRaisesRegex(ValueError,'versioned repository PNG'):
            feed.render_formula(f)

if __name__=='__main__':unittest.main()
