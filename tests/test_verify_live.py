import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from pipeline.verify_live import verify


class VerifyLiveTests(unittest.TestCase):
    def test_old_release_and_missing_news_cannot_pass_as_a_successful_update(self):
        with TemporaryDirectory() as directory:
            stage = Path(directory)
            (stage / 'data').mkdir()
            (stage / 'feeds').mkdir()
            (stage / 'data/periods').mkdir()
            for days in (7, 30, 365):
                (stage / f'data/periods/{days}.json').write_text('{"to":"2026-12-06","items":[]}')
            (stage / 'data/index.json').write_text('["2026-12-06"]')
            (stage / 'data/2026-12-06.json').write_text('{"items":[{"event_id":"new"}]}')
            (stage / 'index.html').write_text('Homepage\n')
            for name in ('latest', 'weekly', 'monthly', 'yearly'):
                (stage / f'feeds/{name}.xml').write_text('<rss><channel/></rss>')
            remote = {str(p.relative_to(stage)).replace('\\', '/'): p.read_bytes()
                      for p in stage.rglob('*') if p.is_file()}
            remote['release.json'] = b'{"commit":"new"}'
            self.assertEqual(verify(stage, 'new', remote.__getitem__)['status'], 'verified')
            # Local Windows checkout and Linux Pages artifact can differ only in
            # text line endings; that must not look like a stale deployment.
            remote['index.html'] = (b'Homepage\n' if remote['index.html'].endswith(b'\r\n')
                                    else b'Homepage\r\n')
            self.assertEqual(verify(stage, 'new', remote.__getitem__)['status'], 'verified')
            remote['release.json'] = b'{"commit":"old"}'
            with self.assertRaises(ValueError): verify(stage, 'new', remote.__getitem__)
            remote['release.json'] = b'{"commit":"new"}'
            remote['data/2026-12-06.json'] = b'{"items":[]}'
            with self.assertRaises(ValueError): verify(stage, 'new', remote.__getitem__)

    def test_stale_period_cannot_pass_while_news_and_feeds_match(self):
        with TemporaryDirectory() as directory:
            stage = Path(directory)
            (stage/'data/periods').mkdir(parents=True)
            (stage/'feeds').mkdir()
            (stage/'index.html').write_text('home')
            (stage/'data/index.json').write_text('[]')
            for days in (7,30,365):
                (stage/f'data/periods/{days}.json').write_text('{"to":"2026-12-12","items":[]}')
            for kind in ('latest','weekly','monthly','yearly'):
                (stage/f'feeds/{kind}.xml').write_text('<rss><channel/></rss>')
            remote = {p.relative_to(stage).as_posix():p.read_bytes() for p in stage.rglob('*') if p.is_file()}
            remote['release.json'] = b'{"commit":"new"}'
            self.assertEqual(verify(stage,'new',remote.__getitem__)['status'],'verified')
            for days in (7,30,365):
                key=f'data/periods/{days}.json'
                before=remote[key];remote[key]=b'{"to":"2026-12-06","items":[]}'
                with self.assertRaisesRegex(ValueError,'Live public content differs'):
                    verify(stage,'new',remote.__getitem__)
                remote[key]=before
