from datetime import datetime, timezone
import unittest
from unittest.mock import MagicMock, patch

from pipeline.news_monitor import canonical_url, parse_feed, parse_index, merge_candidates, select_sources, collect_source, stamp


class MonitorTests(unittest.TestCase):
    def test_valid_rss_denial_stub_is_not_a_current_news_source(self):
        response=MagicMock();response.status=200;response.read1.side_effect=[b'<rss><channel><item><title>No Feed Access</title><link>https://example.com/2026/12/08/</link><pubDate>Tue, 08 Dec 2026 07:00:00 GMT</pubDate></item></channel></rss>',b''];response.__enter__.return_value=response
        with patch('pipeline.news_monitor.urlopen',return_value=response):
            result=collect_source({'id':'T','url':'https://example.com/feed/','region':'大洋洲','method':'rss'})
        self.assertEqual(result['status'],'blocked')
        self.assertEqual(result['count'],0)

    def test_configured_url_date_preserves_calendar_precision_only(self):
        source={'id':'CN','url':'https://example.com/','region':'亚洲','link_pattern':r'/n1/2026/','url_date_pattern':r'/n1/(\d{4}/\d{4})/', 'url_date_format':'%Y/%m%d'}
        rows=parse_index(b'<a href="/n1/2026/1208/report.html">Trade</a><a href="/n1/2026/0231/bad.html">Bad date</a>',source)
        self.assertEqual(rows[0]['source_date'],'2026-12-08')
        self.assertEqual(rows[0]['date_basis'],'url_path')
        self.assertIsNone(rows[0]['published_at'])
        self.assertNotIn('source_date',rows[1])

    def test_numeric_card_date_is_scoped_and_does_not_invent_a_timezone(self):
        source={'id':'GH','url':'https://example.com/','region':'非洲','link_pattern':r'/news/', 'card_tag':'tr','card_date_pattern':r'\b\d{2}-\d{2}-\d{2}\b', 'card_date_format':'%d-%m-%y'}
        row=parse_index(b'<table><tr><td><a href="/news/report">Report</a></td><td>07-12-26</td></tr></table>',source)[0]
        self.assertEqual(row['source_date'],'2026-12-07')
        self.assertIsNone(row['published_at'])

    def test_date_only_datetime_keeps_the_reported_day(self):
        source={'id':'X','url':'https://example.com/','region':'欧洲','link_pattern':r'/news/','card_tag':'article'}
        row=parse_index(b'<article><time datetime="2026-12-08"></time><a href="/news/report">Report</a></article>',source)[0]
        self.assertEqual(row['source_date'],'2026-12-08')
        self.assertIsNone(row['published_at'])

    def test_stream_budget_stops_a_response_that_keeps_sending_small_chunks(self):
        response=MagicMock();response.status=200;response.read1.return_value=b'x';response.__enter__.return_value=response
        with patch('pipeline.news_monitor.urlopen',return_value=response), patch('pipeline.news_monitor.time.monotonic',side_effect=[0,0,30]):
            result=collect_source({'id':'T','url':'https://example.com/feed','region':'欧洲','method':'rss'})
        self.assertEqual(result['status'],'error')
        self.assertIn('read budget',result['error'])

    def test_explicit_central_european_zone_is_not_discarded_or_guessed(self):
        self.assertEqual(stamp('07 Dec 2026 17:07:03 CET'),'2026-12-07T16:07:03+00:00')
        self.assertIsNone(stamp('07 Dec 2026 17:07:03 UNKNOWN'))

    def test_card_time_is_attached_only_to_its_own_article(self):
        source = {'id':'T','url':'https://example.com/news','region':'欧洲','link_pattern':r'/news/[a-z-]+$', 'card_tag':'article'}
        raw = b'<article><time datetime="2026-12-07T12:00:00Z"></time><a href="/news/new-report">New report</a></article><article><a href="/news/unknown-report">Unknown date</a></article>'
        rows = parse_index(raw, source)
        self.assertEqual(rows[0]['published_at'], '2026-12-07T12:00:00+00:00')
        self.assertIsNone(rows[1]['published_at'])

    def test_plain_card_date_keeps_day_precision_without_fabricating_time(self):
        source = {'id':'T','url':'https://example.com/news','region':'美洲','link_pattern':r'/news/[a-z-]+$', 'card_class':'views-row', 'card_date_format':'%B %d, %Y'}
        raw=b'<div class="views-row"><a href="/news/transcript">Transcript released</a><div>December 7, 2026</div></div>'
        row=parse_index(raw,source)[0]
        self.assertEqual(row['source_date'],'2026-12-07')
        self.assertIsNone(row['published_at'])

    def test_http_200_challenge_is_blocked_not_empty(self):
        response=MagicMock();response.status=200;response.read1.side_effect=[b'<html><iframe src="/_Incapsula_Resource">Request unsuccessful</iframe></html>',b''];response.__enter__.return_value=response
        with patch('pipeline.news_monitor.urlopen',return_value=response):
            result=collect_source({'id':'T','url':'https://example.com/news','region':'欧洲','method':'html','link_pattern':r'/news/'})
        self.assertEqual(result['status'],'blocked')

    def test_undated_index_links_do_not_prove_source_is_current(self):
        response=MagicMock();response.status=200;response.read1.side_effect=[b'<a href="/news/one">Specific report</a>',b''];response.__enter__.return_value=response
        with patch('pipeline.news_monitor.urlopen',return_value=response):
            result=collect_source({'id':'T','url':'https://example.com/news','region':'欧洲','method':'html','link_pattern':r'/news/'})
        self.assertEqual(result['status'],'freshness_unknown')
        self.assertEqual(result['count'],1)

    def test_html_document_at_rss_url_is_not_a_valid_empty_feed(self):
        with self.assertRaisesRegex(ValueError,'RSS|Atom'):
            parse_feed(b'<html><body>Home page</body></html>',{'id':'T','url':'https://example.com/feed','region':'欧洲'})

    def test_http_success_with_old_news_is_reported_stale(self):
        response = MagicMock()
        response.status = 200
        response.read1.side_effect = [b'<rss><channel><item><title>Old</title><link>https://example.com/a</link><pubDate>Fri, 01 Jan 2010 00:00:00 GMT</pubDate></item></channel></rss>', b'']
        response.__enter__.return_value = response
        with patch('pipeline.news_monitor.urlopen', return_value=response):
            result = collect_source({'id': 'TEST', 'url': 'https://example.com/feed', 'region': '亚洲', 'method': 'rss'})
        self.assertEqual(result['http_status'], 200)
        self.assertEqual(result['status'], 'stale')

    def test_rss_atom_and_tracking_deduplication(self):
        source = {'id': 'TEST', 'url': 'https://example.com/feed', 'region': '亚洲'}
        rss = b'<rss><channel><item><title>A &amp; B</title><link>https://example.com/news?id=1&amp;utm_source=x</link><pubDate>Sun, 06 Dec 2026 08:00:00 GMT</pubDate></item></channel></rss>'
        row = parse_feed(rss, source)[0]
        self.assertEqual(row['title'], 'A & B')
        self.assertEqual(row['url'], 'https://example.com/news?id=1')
        self.assertEqual(row['published_at'], '2026-12-06T08:00:00+00:00')
        atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Official</title><link href="https://example.com/official"/><updated>2026-12-06T08:00:00Z</updated></entry></feed>'
        self.assertEqual(parse_feed(atom, source)[0]['title'], 'Official')
        self.assertEqual(canonical_url('https://example.com/news?id=1&utm_medium=rss#top'), row['url'])

    def test_index_limits_domain_and_path_and_does_not_invent_dates(self):
        source = {'id': 'TEST', 'url': 'https://example.com/press/', 'region': '亚洲',
                  'link_pattern': r'^https://example\.com/press/news-'}
        html = b'<a href="/press/news-1">A <strong>statement</strong></a><a href="https://evil.test/press/news-2">Other</a><a href="/about">About</a>'
        rows = parse_index(html, source)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['title'], 'A statement')
        self.assertIsNone(rows[0]['published_at'])

    def test_first_discovery_is_retained_and_content_changes_are_recorded(self):
        source = {'id': 'TEST', 'url': 'https://example.com/feed', 'region': '亚洲'}
        rows = parse_feed(b'<rss><channel><item><title>First</title><link>https://example.com/a</link></item></channel></rss>', source)
        first = merge_candidates([], rows, '2026-12-06T08:00:00+00:00')
        second = merge_candidates(first, rows, '2026-12-06T08:15:00+00:00')
        self.assertEqual(second[0]['first_seen_at'], first[0]['first_seen_at'])
        self.assertEqual(second[0]['content_changed_at'], first[0]['content_changed_at'])
        rows[0]['title'] = 'Correction'
        changed = merge_candidates(second, rows, '2026-12-06T08:30:00+00:00')
        self.assertEqual(changed[0]['content_changed_at'], '2026-12-06T08:30:00+00:00')
        self.assertEqual(changed[0]['verification'], 'pending')
        self.assertIsNone(changed[0]['source_to_discovery_seconds'])

    def test_lane_selection_and_disabled_sources(self):
        sources = [{'id': 'A', 'status': 'active', 'monitor_lane': 'urgent'},
                   {'id': 'B', 'status': 'pending_validation'},
                   {'id': 'C', 'status': 'disabled', 'monitor_lane': 'urgent'},
                   {'id': 'D', 'method': 'manual'}]
        self.assertEqual([s['id'] for s in select_sources(sources, 'urgent')], ['A'])
        self.assertEqual([s['id'] for s in select_sources(sources, 'routine')], ['B', 'D'])
