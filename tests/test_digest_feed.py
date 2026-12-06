from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from pipeline.digest_feed import bounds, refresh, build_digest_feed, render_report, build_opml, stage_subscriptions


class DigestTests(unittest.TestCase):
    def test_download_package_contains_valid_utf8_three_feed_list(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'digests').mkdir()
            (root / 'periods').mkdir()
            for days in (7, 30, 365):
                (root / 'periods' / f'{days}.json').write_text(json.dumps({
                    'mode': 'reviewed', 'from': '2026-12-01', 'to': '2026-12-06', 'items': []}))
            target = root / 'site'
            target.mkdir()
            stage_subscriptions(root, target)
            with ZipFile(target / 'subscriptions-reports.zip') as package:
                self.assertEqual(package.namelist(), ['subscriptions-reports.opml'])
                data = package.read('subscriptions-reports.opml')
                self.assertIn('周报', data.decode('utf-8'))
                self.assertEqual(len(ET.fromstring(data).findall('body/outline/outline')), 3)
            self.assertIn('download="subscriptions-reports.opml"',
                          (target / 'subscriptions.html').read_text(encoding='utf-8'))
            with ZipFile(target / 'neican-subscriptions.zip') as package:
                fresh = ET.fromstring(package.read('neican-subscriptions.opml'))
                urls = [n.attrib['xmlUrl'] for n in fresh.findall('body/outline/outline')]
                self.assertEqual(len(urls), 4)
                self.assertTrue(all('/feeds/' in url for url in urls))

    def test_reports_only_import_does_not_duplicate_latest_feed(self):
        outlines = ET.fromstring(build_opml(include_latest=False)).findall('body/outline/outline')
        self.assertEqual(len(outlines), 3)
        self.assertEqual({item.attrib['xmlUrl'].rsplit('/', 1)[1] for item in outlines},
                         {'weekly.xml', 'monthly.xml', 'yearly.xml'})

    def test_calendar_boundaries(self):
        self.assertEqual(tuple(map(str, bounds('weekly', '2027-01-01'))), ('2026-12-28', '2027-01-03'))
        self.assertEqual(str(bounds('monthly', '2028-02-15')[1]), '2028-02-29')
        self.assertEqual(str(bounds('yearly', '2027-01-01')[0]), '2027-01-01')

    def test_revision_uses_latest_archive_but_keeps_original_period(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'index.json').write_text('["2026-12-06", "2026-12-07"]')
            for day, title in [('2026-12-06', 'Original'), ('2026-12-07', 'Revised')]:
                (root / f'{day}.json').write_text(json.dumps({'items': [
                    {'event_id': 'same', 'title': title, 'time': '2026-12-06'}]}))
            reports = refresh(root, datetime.fromisoformat('2026-12-07T00:15:00+08:00'))
            week = next(r for r in reports if r['kind'] == 'weekly')
            self.assertEqual(week['from'], '2026-11-30')
            self.assertEqual(week['items'][0]['title'], 'Revised')
            self.assertEqual(week['status'], 'ongoing')

    def test_persistent_identity_changes_and_single_closure_notice(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'index.json').write_text('["2026-12-06"]')
            def write(title):
                (root / '2026-12-06.json').write_text(json.dumps({'items': [
                    {'event_id': 'one', 'title': title, 'time': '2026-12-06', 'facts': '<script>x</script>',
                     'sources': [{'name': 'Source', 'url': 'https://example.com'}]},
                    {'event_id': 'one', 'title': title, 'time': '2026-12-06'},
                    {'event_id': 'hidden', 'title': 'Private', 'time': '2026-12-06', 'display_level': 'C'},
                    {'event_id': 'next', 'title': 'Next', 'time': '2026-12-06T20:00:00Z'}]}))
            write('First')
            first = refresh(root, datetime.fromisoformat('2026-12-06T23:00:00+08:00'))
            week = next(r for r in first if r['id'] == 'weekly-2026-11-30')
            self.assertEqual(len(week['items']), 1)
            self.assertEqual(week['status'], 'ongoing')
            unchanged = refresh(root, datetime.fromisoformat('2026-12-06T23:30:00+08:00'))
            self.assertEqual(next(r for r in unchanged if r['id'] == week['id']), week)
            write('Updated & title')
            updated = refresh(root, datetime.fromisoformat('2026-12-06T23:40:00+08:00'))
            changed = next(r for r in updated if r['id'] == week['id'])
            self.assertEqual(changed['first_published_at'], week['first_published_at'])
            self.assertNotEqual(changed['updated_at'], week['updated_at'])
            self.assertNotIn('<script>', render_report(changed))
            closed = refresh(root, datetime.fromisoformat('2026-12-07T08:15:00+08:00'))
            feed = ET.fromstring(build_digest_feed(closed, 'weekly'))
            ids = [n.text for n in feed.findall('channel/item/guid')]
            self.assertEqual(ids.count('ge-neican:digest:weekly-2026-11-30:closed'), 1)
            again = refresh(root, datetime.fromisoformat('2026-12-07T12:15:00+08:00'))
            self.assertEqual(build_digest_feed(closed, 'weekly'), build_digest_feed(again, 'weekly'))
            self.assertEqual(len(ET.fromstring(build_opml()).findall('body/outline/outline')), 4)
            write('Correction after closure')
            corrected = refresh(root, datetime.fromisoformat('2026-12-08T08:15:00+08:00'))
            corrected_ids = [n.text for n in ET.fromstring(build_digest_feed(corrected, 'weekly')).findall('channel/item/guid')]
            self.assertEqual(ids, corrected_ids)
            self.assertEqual(next(r for r in corrected if r['id'] == week['id'])['closure_notice_at'],
                             next(r for r in closed if r['id'] == week['id'])['closure_notice_at'])


if __name__ == '__main__':
    unittest.main()
