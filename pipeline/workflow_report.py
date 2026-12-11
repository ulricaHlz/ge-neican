"""Derived operational view, never an approval database or a source reader."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

try:
    from .editorial_status import aware, repository_status, SG
except ImportError:
    from editorial_status import aware, repository_status, SG


def read(path, default=None):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def valid_time(value):
    try:
        return aware(value)
    except (ValueError, TypeError, AttributeError):
        return None


def build_report(root, now, revision=None, acceptance=None):
    instant = aware(now)
    today = instant.astimezone(SG).date()
    days = read(root / 'data/index.json', [])
    public = {r['event_id']: r for day in days
              for r in read(root / f'data/{day}.json')['items'] if r.get('event_id')}
    status = repository_status(root, now)
    runs = [dict(read(p), audit_file='data/editorial-runs/' + p.name)
            for p in (root / 'data/editorial-runs').glob('*.json')]
    runs = [r for r in runs if valid_time(r.get('reviewed_at')) and aware(r['reviewed_at']) <= instant]
    latest = max(runs, key=lambda r: (aware(r['reviewed_at']), r['audit_file']), default={})
    stored = set()
    pending = {d['lead_id'] for d in latest.get('decisions', []) if d['decision'] == 'approved'}
    for decision in latest.get('decisions', []):
        approval = decision.get('approval_file')
        if decision['decision'] != 'approved' or not approval:
            continue
        receipt = read(root / 'data/publication' / approval, {})
        at = valid_time(receipt.get('stored_at'))
        if at and aware(latest['reviewed_at']) <= at <= instant:
            ids = {e['event_id'] for e in receipt.get('events', [])} & public.keys()
            if ids:
                stored.update(ids)
                pending.discard(decision['lead_id'])
    def is_today(value):
        at = valid_time(value)
        return bool(at and at <= instant and at.astimezone(SG).date() == today)

    theater_config = read(root / 'registry/theater-watch.json', {})
    minimum = theater_config.get('daily_update_goal', {}).get('minimum_distinct_events_per_theater', 5)
    theaters = {}
    for theater in theater_config.get('theaters', []):
        eligible = []
        for identity, event in public.items():
            if not {theater['tag'], theater['name']} & set(event.get('theaters', [])):
                continue
            # A newly stored older backfill is not today's theater development.
            age = (today - datetime.fromisoformat(event['time']).date()).days
            new = is_today(event.get('published_at')) and 0 <= age <= 3
            changed = any(u.get('kind') in ('substantive_update', 'claim_revision') and is_today(u.get('at'))
                          for u in event.get('updates', []))
            if new or changed:
                eligible.append(identity)
        theaters[theater['name']] = dict(event_ids=sorted(eligible), distinct_events=len(eligible),
                                        minimum_goal=minimum, minimum_gap=max(0, minimum-len(eligible)))
    audio_raw = read(root / 'data/audio-runs/latest.json', {})
    audio = {k: audio_raw[k] for k in ('finished_at', 'checked_at', 'attempted_this_run',
             'completed_this_run', 'failed_this_run', 'pending_total', 'completed_total', 'completed_unique_episodes') if k in audio_raw}
    audio_time = valid_time(audio.get('finished_at') or audio.get('checked_at'))
    age_hours = (instant-audio_time).total_seconds()/3600 if audio_time else None
    audio['status'] = ('unknown' if age_hours is None or age_hours < 0 else 'stale' if age_hours > 8
                       else 'attention' if audio.get('failed_this_run') or audio.get('pending_total') else 'receipt_current')
    audio['execution_status'] = audio['status']
    handoff = audio_raw.get('lead_handoff', {})
    handoff = handoff if isinstance(handoff, dict) else {}
    allowed_handoffs = {'unknown', 'not_required', 'handed_off', 'remote_verified', 'private_by_user',
                        'pending', 'prepared_not_remotely_verified', 'pending_public_approval',
                        'blocked_by_public_disclosure_approval', 'blocked_by_github_write_403',
                        'blocked_by_automatic_approval_review'}
    handoff_status = handoff.get('status')
    handoff_status = handoff_status if isinstance(handoff_status, str) and handoff_status in allowed_handoffs else 'unknown'
    audio['handoff'] = dict(status=handoff_status)
    count = handoff.get('lead_count')
    if type(count) is int and count >= 0:
        audio['handoff']['lead_count'] = count
    if audio['status'] == 'receipt_current' and handoff_status not in {
            'unknown', 'not_required', 'handed_off', 'remote_verified', 'private_by_user'}:
        audio['status'] = 'attention'
    audio_policy = read(root / 'registry/audio-policy.json', {})
    audio['ximalaya'] = ('not_required_by_user' if audio_policy.get('ximalaya', {}).get('enabled') is False
                         else audio_raw.get('discovery', {}).get('ximalaya', 'coverage_unknown'))
    audio['evidence_file'] = 'data/audio-runs/latest.json' if audio_raw else None
    relay = []
    for row in read(root / 'data/relay-state.json', {}).get('inputs', []):
        at = valid_time(row.get('last_successful_read_at'))
        age = (instant-at).total_seconds()/3600 if at else None
        relay.append(dict(chat_id=row['chat_id'], last_successful_read_at=row.get('last_successful_read_at'),
                          gap=row.get('gap'), status='attention' if row.get('gap') else
                          'unknown' if age is None or age < 0 else 'stale' if age > 8 else 'receipt_current'))
    execution = read(root / 'data/relay-state.json', {}).get('execution', {})
    execution = execution if isinstance(execution, dict) else {}
    execution_status = execution.get('status')
    allowed_execution = {'source_access_limited', 'checked', 'metadata_unchanged', 'unknown'}
    relay_execution = dict(status=execution_status if isinstance(execution_status, str)
                           and execution_status in allowed_execution else 'unknown')
    checked = valid_time(execution.get('checked_at'))
    if checked and checked <= instant:
        relay_execution['checked_at'] = execution['checked_at']
    for key in ('sources_checked', 'sources_available', 'sources_unavailable', 'public_batches_written'):
        value = execution.get(key)
        if type(value) is int and value >= 0:
            relay_execution[key] = value
    deployment = dict(status='not_checked', revision=revision)
    if acceptance:
        required = {'release.json', 'index.html', 'data/index.json', *[f'data/{d}.json' for d in days],
                    *[f'feeds/{n}.xml' for n in ('latest', 'weekly', 'monthly', 'yearly')]}
        at = valid_time(acceptance.get('checked_at'))
        verified = (revision and acceptance.get('revision') == revision and acceptance.get('status') == 'verified'
                    and at and at <= instant and required <= set(acceptance.get('paths', [])))
        deployment.update(status='verified' if verified else 'not_verified',
                          checked_at=acceptance.get('checked_at'), evidence_file='live-verification.json')
    source_health = read(root / 'data/source-health.json', {})
    source_rows = source_health.get('sources', {})
    attention = [dict(source_id=k, status=v['status'], url=v.get('url'), error=v.get('error'),
                      environment=v.get('environment'), last_attempt_at=v.get('last_attempt_at'), retry_after=v.get('retry_after'),
                      consecutive_failures=v.get('consecutive_failures', 0))
                 for k, v in sorted(source_rows.items()) if v['status'] not in {'ok', 'dated_index'}]
    source_summary = dict(evidence_file='data/source-health.json', generated_at=source_health.get('generated_at'),
                          counts=source_health.get('counts', {}), attention=attention[:12],
                          remaining_attention=max(0, len(attention)-12),
                          notice='Latest recorded checks, not permanent availability. Unknown date is not current; candidates are not verified news.')
    queue = read(root / 'data/lead-queue-summary.json', {})
    return dict(schema_version=1, generated_at=now, date=today.isoformat(), timezone='Asia/Singapore',
                revision=revision, model_calls=0,
                queue=dict(counts=queue.get('counts'), generated_at=queue.get('generated_at'),
                           evidence_file='data/lead-queue-summary.json'),
                editorial=dict(counts=status['counts'], due_items=status['due_items'],
                               remaining_due=status['remaining_due']),
                latest_editorial=dict(audit_file=latest.get('audit_file'), reviewed_at=latest.get('reviewed_at'),
                    stored_event_ids=sorted(stored), approved_not_stored=sorted(pending),
                    held=[dict(lead_id=d['lead_id'], reason=d.get('reason')) for d in latest.get('decisions', []) if d['decision']=='held'],
                    rejected_count=sum(d['decision']=='rejected' for d in latest.get('decisions', []))),
                daily_coverage=status['daily_coverage'], theaters=theaters, audio=audio, relay=relay, relay_execution=relay_execution, source_health=source_summary,
                deployment=deployment,
                notice='Derived view of existing evidence. Receipt current is not full coverage. Stored is not deployed. Theater counts use explicit tags; suspected duplicate event IDs require editorial correction. No factual approval or source read is implied.')


def write_report(root, output, now, revision=None, acceptance=None):
    report = build_report(root, now, revision, acceptance)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--revision')
    parser.add_argument('--acceptance', type=Path)
    args = parser.parse_args()
    result = write_report(args.root, args.output, datetime.now(timezone.utc).isoformat(timespec='seconds'),
                          args.revision, read(args.acceptance) if args.acceptance else None)
    print(json.dumps(dict(report=str(args.output), deployment=result['deployment']['status'], model_calls=0)))
