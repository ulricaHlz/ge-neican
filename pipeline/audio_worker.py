"""Local CPU podcast worker: durable private audio, transcripts and retry state.

This worker never approves news, writes public archives, or calls a GPU/API.
Only a metadata-only receipt may be submitted to the repository.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import shutil
import urllib.request
from urllib.parse import urlsplit, urlunsplit

try:
    from .audio_queue import merge_episodes, select_work, mark_failure
    from .audio_transcribe import discover, download, transcribe
except ImportError:
    from audio_queue import merge_episodes, select_work, mark_failure
    from audio_transcribe import discover, download, transcribe

SHOW = 'https://www.xiaoyuzhoufm.com/podcast/69f28bdc1dc6a6d4d79670ad'


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temporary, path)


class NextData(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inside, self.parts = False, []

    def handle_starttag(self, tag, attrs):
        if tag == 'script' and dict(attrs).get('id') == '__NEXT_DATA__':
            self.inside = True

    def handle_endtag(self, tag):
        if tag == 'script':
            self.inside = False

    def handle_data(self, data):
        if self.inside:
            self.parts.append(data)


def parse_listing(page, now):
    parser = NextData()
    parser.feed(page)
    podcast = json.loads(''.join(parser.parts))['props']['pageProps']['podcast']
    rows, dates = [], []
    for row in podcast.get('episodes', []):
        published = datetime.fromisoformat(row['pubDate'].replace('Z', '+00:00'))
        if published.tzinfo is None:
            raise ValueError('Exact timezone-aware episode publication required')
        dates.append(published)
        if not timedelta(0) <= now - published <= timedelta(hours=72):
            continue
        eid = row['eid']
        if not eid.isalnum():
            raise ValueError('Invalid episode ID')
        rows.append(dict(episode_id=eid, title=row['title'], published_at=row['pubDate'],
                         url='https://www.xiaoyuzhoufm.com/episode/' + eid,
                         audio_url=row.get('enclosure', {}).get('url'), duration=row.get('duration'),
                         status='pending_audio_asr', transcript_available=False))
    coverage = dict(visible_episodes=len(dates), discovered_past_72h=len(rows),
                    discovered_past_24h=sum(now - datetime.fromisoformat(r['published_at'].replace('Z', '+00:00'))
                                             <= timedelta(hours=24) for r in rows),
                    visible_list_reaches_72h_boundary=bool(dates and min(dates) <= now - timedelta(hours=72)),
                    ximalaya='not_required_by_user')
    return rows, coverage


def media_identity(url):
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, '', ''))


def execute_transcription(row, output, root, model):
    if shutil.disk_usage(root).free < 32 * 1024 * 1024:
        raise OSError('Insufficient disk space: at least 32 MiB free required before another episode')
    info = discover(row['url'])
    queued = row.get('audio_url')
    if queued and media_identity(queued) != media_identity(info['audio_url']):
        raise ValueError('Queued audio asset was replaced; refusing to transcribe a different version')
    audio = output.with_suffix('.m4a')
    output.parent.mkdir(parents=True, exist_ok=True)
    if not audio.exists():
        download(info['audio_url'], audio)
    transcribe(info, audio, output, model)


def assign_transcript_paths(rows):
    """Keep a replacement media asset separate from its episode's old transcript."""
    owners = {}
    for row in rows:
        episode_id = row['episode_id']
        identity = media_identity(row.get('audio_url') or row['url'])
        owner = owners.setdefault(episode_id, identity)
        if not row.get('transcript_relative_path'):
            prefix = Path(episode_id)
            if identity != owner:
                prefix = prefix / 'revisions' / hashlib.sha256(identity.encode()).hexdigest()[:20]
            row['transcript_relative_path'] = (prefix / 'transcript.json').as_posix()


def private_transcript_path(root, row):
    path = root / row['transcript_relative_path']
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('Private transcript must remain inside the audio work directory')
    return path


def run_batch(root, page, now, transcriber, max_episodes=2, keep_audio=False, episode_ids=None):
    root = Path(root)
    ledger = root / 'audio-state.json'
    state = json.loads(ledger.read_text(encoding='utf-8')) if ledger.exists() else {'items': []}
    rows, coverage = parse_listing(page, now)
    state['items'] = merge_episodes(state['items'], rows)
    assign_transcript_paths(state['items'])
    # Historical metadata alone is insufficient: verify each claimed private file.
    recovered = []
    for row in state['items']:
        transcript = private_transcript_path(root, row)
        audio = transcript.with_suffix('.m4a')
        if transcript.exists() and audio.exists() and audio.stat().st_size:
            try:
                saved = json.loads(transcript.read_text(encoding='utf-8'))
                if saved.get('status') == 'machine_transcript_unreviewed' and saved.get('segments'):
                    was_completed = bool(row.get('transcript_available'))
                    row.update(status='machine_transcript_unreviewed', transcript_available=True,
                               transcript_storage='private', segment_count=len(saved['segments']),
                               transcript_sha256=hashlib.sha256(transcript.read_bytes()).hexdigest(),
                               audio_sha256=hashlib.sha256(audio.read_bytes()).hexdigest(), audio_bytes=audio.stat().st_size)
                    if not was_completed:
                        recovered.append(row['episode_id'])
            except (ValueError, OSError):
                pass
        if row.get('status') == 'machine_transcript_unreviewed':
            verified_saved = (transcript.exists() and row.get('transcript_sha256') ==
                              hashlib.sha256(transcript.read_bytes()).hexdigest() and row.get('audio_sha256'))
            if not transcript.exists() or (not audio.exists() and not verified_saved):
                row.update(status='pending_audio_asr', transcript_available=False)
            elif not keep_audio and audio.exists() and verified_saved:
                # Audio is a reproducible download cache; keep the private transcript and audit hashes.
                audio.unlink()
                row['audio_removed_after_success'] = True
    result = dict(kind='audio_execution', checked_at=now.isoformat(timespec='seconds'),
                  discovery=coverage, attempted_this_run=0, completed_this_run=0,
                  failed_this_run=0, episodes=[], recovered_private_transcripts=recovered, gpu_called=False)
    write_json(ledger, state)
    selection = state['items']
    retry_hours = 72
    if episode_ids:
        selection = [r for r in selection if r['episode_id'] in set(episode_ids)]
        if set(episode_ids) - {r['episode_id'] for r in selection}:
            raise ValueError('Explicit backfill IDs must already exist in the durable queue')
        ages = [(now - datetime.fromisoformat(r['published_at'].replace('Z', '+00:00'))).total_seconds() / 3600
                for r in selection]
        retry_hours = max(72, int(max(ages, default=0)) + 1)
        result['explicit_backfill_ids'] = list(episode_ids)
    work = select_work(selection, now, retry_hours=retry_hours)[:max_episodes]
    for row in work:
        result['attempted_this_run'] += 1
        output = private_transcript_path(root, row)
        receipt = dict(episode_id=row['episode_id'], url=row['url'], title=row['title'],
                       published_at=row['published_at'])
        try:
            if not output.exists():
                transcriber(row, output)
            transcript = json.loads(output.read_text(encoding='utf-8'))
            segments = transcript.get('segments', [])
            if not segments or not any(s.get('text', '').strip() for s in segments):
                raise ValueError('No actual speech transcript produced')
            audio = output.with_suffix('.m4a')
            if not audio.exists() or not audio.stat().st_size:
                raise ValueError('Complete local audio file required')
            row.update(status='machine_transcript_unreviewed', transcript_available=True,
                       transcript_storage='private', completed_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                       segment_count=len(segments), attempts=0)
            row.pop('retry_after', None)
            row.pop('last_error', None)
            receipt.update(status=row['status'], segment_count=len(segments),
                           audio_bytes=audio.stat().st_size if audio.exists() else None,
                           audio_sha256=hashlib.sha256(audio.read_bytes()).hexdigest() if audio.exists() else None,
                           audio_duration_seconds=transcript.get('audio_duration_seconds'),
                           final_speech_end=segments[-1].get('end'), model=transcript.get('model'),
                           transcript_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
                           transcript_storage='private', fact_verification='pending')
            row.update(audio_sha256=receipt['audio_sha256'], audio_bytes=receipt['audio_bytes'],
                       transcript_sha256=receipt['transcript_sha256'])
            write_json(ledger, state)
            if not keep_audio:
                audio.unlink()
                row['audio_removed_after_success'] = True
                receipt['audio_storage'] = 'download_cache_removed_after_success'
            result['completed_this_run'] += 1
        except Exception as error:
            row.update(mark_failure(row, 'asr', type(error).__name__ + ': ' + str(error), now))
            receipt.update(status=row['status'], error=row['last_error'])
            result['failed_this_run'] += 1
        result['episodes'].append(receipt)
        write_json(ledger, state)
        write_json(root / 'last-run.json', result)
    result['pending_total'] = sum(not x.get('transcript_available') for x in state['items'])
    result['completed_total'] = sum(bool(x.get('transcript_available')) for x in state['items'])
    result['completed_unique_episodes'] = len({x['episode_id'] for x in state['items'] if x.get('transcript_available')})
    result['finished_at'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
    write_json(root / 'last-run.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--show-url', default=SHOW)
    parser.add_argument('--model', default='small')
    parser.add_argument('--max-episodes', type=int, default=2)
    parser.add_argument('--keep-audio', action='store_true')
    parser.add_argument('--episode-id', action='append', help='Explicitly backfill an already queued episode, even after 72h')
    args = parser.parse_args()
    if args.max_episodes < 1:
        parser.error('--max-episodes must be positive')
    # Use the operating system trust store; never disable TLS verification.
    import truststore
    truststore.inject_into_ssl()
    args.root.mkdir(parents=True, exist_ok=True)
    lock = args.root / 'worker.lock'
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit('Another worker owns worker.lock; inspect the process before removing a stale lock')
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(str(os.getpid()))
        request = urllib.request.Request(args.show_url, headers={'User-Agent': 'Mozilla/5.0'})
        page = urllib.request.urlopen(request, timeout=30).read().decode('utf-8')
        def execute(row, output):
            execute_transcription(row, output, args.root, args.model)
        result = run_batch(args.root, page, datetime.now(timezone.utc), execute, args.max_episodes, args.keep_audio, args.episode_id)
        print(json.dumps(result, ensure_ascii=False))
        if result['failed_this_run']:
            raise SystemExit(1)
    except Exception as error:
        write_json(args.root / 'last-failure.json', dict(checked_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                   stage='discovery_or_worker', error=type(error).__name__ + ': ' + str(error)))
        raise
    finally:
        lock.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
