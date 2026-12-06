from datetime import datetime, timezone
import unittest
from unittest.mock import MagicMock, patch

from pipeline.news_monitor import canonical_url, parse_feed, parse_index, merge_candidates, select_sources, collect_source


class MonitorTests(unittest.TestCase):
    def test_http_success_with_old_news_is_reported_stale(self):
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'<rss><channel><item><title>Old</title><link>https://example.com/a</link><pubDate>Fri, 01 Jan 2010 00:00:00 GMT</pubDate></item></channel></rss>'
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
