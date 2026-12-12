import json
from pathlib import Path
import tempfile
import unittest
from pipeline.queue_retry import import_snapshots


class QueueSnapshotTests(unittest.TestCase):
    def test_older_artifact_cannot_overwrite_newer_remote_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);repo=root/'repo';source=root/'input'
            folder=source/'news-monitor-urgent';folder.mkdir(parents=True)
            (folder/'health.json').write_text(json.dumps({'checked_at':'2026-12-12T01:00:00Z'}))
            (folder/'candidates.json').write_text('["old"]')
            target=repo/'data/discovery-health/urgent.json';target.parent.mkdir(parents=True)
            target.write_text(json.dumps({'checked_at':'2026-12-12T02:00:00Z'}))
            candidates=repo/'data/discovery/urgent.json';candidates.parent.mkdir(parents=True);candidates.write_text('["new"]')
            import_snapshots(repo,source)
            self.assertEqual(json.loads(candidates.read_text()),['new'])

    def test_newer_pair_is_copied_without_touching_the_other_lane(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);repo=root/'repo';source=root/'input'
            folder=source/'news-monitor-routine';folder.mkdir(parents=True)
            (folder/'health.json').write_text(json.dumps({'checked_at':'2026-12-12T02:00:00Z'}))
            (folder/'candidates.json').write_text('["candidate"]')
            import_snapshots(repo,source)
            self.assertEqual(json.loads((repo/'data/discovery/routine.json').read_text()),['candidate'])
            self.assertFalse((repo/'data/discovery/urgent.json').exists())

    def test_partial_artifact_is_not_reported_imported(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            with self.assertRaisesRegex(ValueError,'No complete'):
                import_snapshots(root/'repo',root/'input')

    def test_bad_timestamp_fails_instead_of_refreshing_freshness(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);folder=root/'input/news-monitor-urgent';folder.mkdir(parents=True)
            (folder/'health.json').write_text('{"checked_at":"2026-12-12T02:00:00"}')
            (folder/'candidates.json').write_text('[]')
            with self.assertRaisesRegex(ValueError,'timezone'):
                import_snapshots(root/'repo',root/'input')
