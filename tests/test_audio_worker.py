import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from pipeline import audio_worker as worker

from pipeline.audio_worker import parse_listing, run_batch


NOW = datetime(2026, 12, 7, 20, tzinfo=timezone.utc)


def listing(episodes):
    payload = {'props': {'pageProps': {'podcast': {'episodes': episodes}}}}
    return '<script id="__NEXT_DATA__" type="application/json">' + json.dumps(payload) + '</script>'


def episode(eid, published):
    return dict(eid=eid, title='Actual episode ' + eid, pubDate=published, duration=120,
                enclosure={'url': 'https://media.example/' + eid + '.m4a'})


class AudioWorkerTests(unittest.TestCase):
    def test_production_executor_rejects_replaced_queued_asset_before_download(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            row = dict(url='https://www.xiaoyuzhoufm.com/episode/one',
                       audio_url='https://media.example/original.m4a')
            with patch.object(worker, 'discover', return_value=dict(audio_url='https://media.example/new.m4a')), \
                 patch.object(worker, 'download') as download, patch.object(worker, 'transcribe') as transcribe:
                with self.assertRaisesRegex(ValueError, 'replaced'):
                    worker.execute_transcription(row, root / 'transcript.json', root, 'small')
                download.assert_not_called()
                transcribe.assert_not_called()

    def test_production_executor_accepts_refreshed_signature_for_same_asset(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            row = dict(url='https://www.xiaoyuzhoufm.com/episode/one',
                       audio_url='https://media.example/same.m4a?signature=old')
            info = dict(audio_url='https://media.example/same.m4a?signature=new')
            with patch.object(worker, 'discover', return_value=info), \
                 patch.object(worker, 'download') as download, patch.object(worker, 'transcribe') as transcribe:
                output = root / 'transcript.json'
                worker.execute_transcription(row, output, root, 'small')
                download.assert_called_once_with(info['audio_url'], output.with_suffix('.m4a'))
                transcribe.assert_called_once_with(info, output.with_suffix('.m4a'), output, 'small')

    def test_replaced_audio_keeps_old_transcript_and_transcribes_new_asset_once(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            calls = []
            def transcribe(row, output):
                calls.append(row['audio_url'])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps({'status': 'machine_transcript_unreviewed',
                    'segments': [{'start': 0, 'end': 10, 'text': row['audio_url']}]}), encoding='utf-8')
                output.with_suffix('.m4a').write_bytes(row['audio_url'].encode())
            original = episode('one', '2026-12-07T16:00:00Z')
            run_batch(root, listing([original]), NOW, transcribe)
            original_bytes = (root / 'one/transcript.json').read_bytes()
            replacement = episode('one', '2026-12-07T16:00:00Z')
            replacement['enclosure']['url'] = 'https://media.example/replacement.m4a'
            result = run_batch(root, listing([replacement]), NOW, transcribe)
            self.assertEqual(result['completed_this_run'], 1)
            self.assertEqual(result['failed_this_run'], 0)
            self.assertEqual((root / 'one/transcript.json').read_bytes(), original_bytes)
            self.assertEqual(len(list((root / 'one').rglob('transcript.json'))), 2)
            again = run_batch(root, listing([replacement]), NOW, transcribe)
            self.assertEqual(again['attempted_this_run'], 0)
            self.assertEqual(len(calls), 2)

    def test_explicit_backfill_does_not_lose_queued_episode_after_72h(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            row = dict(episode_id='old', title='Explicit backlog', published_at='2026-12-04T10:00:00Z',
                       url='https://www.xiaoyuzhoufm.com/episode/old', audio_url='https://media.example/old.m4a',
                       status='pending_audio_asr', transcript_available=False)
            (root / 'audio-state.json').write_text(json.dumps({'items': [row]}), encoding='utf-8')
            def transcribe(row, output):
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps({'status': 'machine_transcript_unreviewed',
                    'segments': [{'start': 0, 'end': 10, 'text': 'Actual speech'}]}), encoding='utf-8')
                output.with_suffix('.m4a').write_bytes(b'complete test audio')
            result = run_batch(root, listing([]), NOW, transcribe, episode_ids=['old'])
            self.assertEqual(result['completed_this_run'], 1)

    def test_legacy_completed_private_files_are_hashed_before_cache_cleanup(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / 'one'
            folder.mkdir()
            (folder / 'transcript.json').write_text(json.dumps({'status': 'machine_transcript_unreviewed',
                'segments': [{'start': 0, 'end': 120, 'text': 'speech'}]}), encoding='utf-8')
            (folder / 'transcript.m4a').write_bytes(b'complete test audio')
            (root / 'audio-state.json').write_text(json.dumps({'items': [dict(episode_id='one',
                url='https://www.xiaoyuzhoufm.com/episode/one', audio_url='https://media.example/one.m4a',
                published_at='2026-12-07T16:00:00Z', status='machine_transcript_unreviewed',
                transcript_available=True)]}), encoding='utf-8')
            run_batch(root, listing([episode('one', '2026-12-07T16:00:00Z')]), NOW, lambda *args: None,
                      max_episodes=0)
            self.assertFalse((folder / 'transcript.m4a').exists())
            saved = json.loads((root / 'audio-state.json').read_text(encoding='utf-8'))['items'][0]
            self.assertTrue(saved['transcript_sha256'])
            self.assertEqual(saved['status'], 'machine_transcript_unreviewed')

    def test_listing_uses_exact_public_dates_and_reports_a_pagination_gap(self):
        rows, coverage = parse_listing(listing([episode('one', '2026-12-07T16:00:00Z'),
                                               episode('old', '2026-12-01T16:00:00Z')]), NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['published_at'], '2026-12-07T16:00:00Z')
        self.assertTrue(coverage['visible_list_reaches_72h_boundary'])
        _, short = parse_listing(listing([episode('one', '2026-12-07T16:00:00Z')]), NOW)
        self.assertFalse(short['visible_list_reaches_72h_boundary'])

    def test_success_is_persisted_and_not_retranscribed_on_second_run(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            calls = []
            def transcribe(row, output):
                calls.append(row['episode_id'])
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps({'status': 'machine_transcript_unreviewed',
                                              'segments': [{'start': 0, 'end': 120, 'text': 'speech'}],
                                              'audio_duration_seconds': 120}), encoding='utf-8')
                output.with_suffix('.m4a').write_bytes(b'complete test audio')
            html = listing([episode('one', '2026-12-07T16:00:00Z')])
            self.assertEqual(run_batch(root, html, NOW, transcribe)['completed_this_run'], 1)
            self.assertEqual(run_batch(root, html, NOW, transcribe)['completed_this_run'], 0)
            self.assertEqual(calls, ['one'])

    def test_failure_keeps_backlog_and_does_not_block_another_episode(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            def transcribe(row, output):
                if row['episode_id'] == 'new':
                    raise RuntimeError('ASR unavailable')
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps({'status': 'machine_transcript_unreviewed',
                                              'segments': [{'start': 0, 'end': 120, 'text': 'speech'}]}), encoding='utf-8')
                output.with_suffix('.m4a').write_bytes(b'complete test audio')
            html = listing([episode('new', '2026-12-07T16:00:00Z'), episode('old', '2026-12-06T16:00:00Z')])
            result = run_batch(root, html, NOW, transcribe)
            self.assertEqual(result['completed_this_run'], 1)
            self.assertEqual(result['failed_this_run'], 1)
            state = json.loads((root / 'audio-state.json').read_text(encoding='utf-8'))
            failed = next(x for x in state['items'] if x['episode_id'] == 'new')
            self.assertNotEqual(failed['status'], 'machine_transcript_unreviewed')
            self.assertIn('retry_after', failed)

    def test_empty_transcript_or_missing_private_file_is_not_success(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            html = listing([episode('one', '2026-12-07T16:00:00Z')])
            def no_speech(row, output):
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text('{"segments": []}', encoding='utf-8')
            self.assertEqual(run_batch(root, html, NOW, no_speech)['completed_this_run'], 0)

    def test_batch_limit_keeps_unattempted_episodes_pending(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            html = listing([episode('one', '2026-12-07T16:00:00Z'), episode('two', '2026-12-06T16:00:00Z')])
            result = run_batch(root, html, NOW, lambda row, output: None, max_episodes=1)
            self.assertEqual(result['attempted_this_run'], 1)
            self.assertGreaterEqual(result['pending_total'], 2)
