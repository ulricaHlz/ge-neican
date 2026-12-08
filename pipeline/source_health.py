"""Remember actual discovery attempts; no model calls or factual approvals."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

FAILURES = {'error', 'blocked', 'empty', 'stale'}


def at(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Source checks need timezone-aware timestamps')
    return result


def should_check(row, now, signature=None):
    if signature and row.get('signature') != signature:
        return True
    return not row.get('retry_after') or at(row['retry_after']) <= at(now)


def merge_health(previous, reports):
    sources = {k: dict(v) for k, v in previous.get('sources', {}).items()}
    for report in sorted(reports, key=lambda r: at(r['checked_at'])):
        checked = report['checked_at']
        for observation in report['health']:
            key = observation['source_id']
            old = sources.get(key, {})
            if observation['status'] == 'backoff' or ((old.get('last_observed_at') or old.get('last_attempt_at')) and at(old.get('last_observed_at') or old['last_attempt_at']) >= at(checked)):
                continue
            failed = observation['status'] in FAILURES
            changed = observation.get('signature') and observation['signature'] != old.get('signature')
            consecutive = (0 if changed else old.get('consecutive_failures', 0)) + 1 if failed else 0
            row = {k: v for k, v in observation.items() if k != 'items'}
            row.update(environment=report.get('environment', 'unspecified'), last_observed_at=checked, last_attempt_at=(old.get('last_attempt_at') if observation['status'] == 'manual_pending' else checked), consecutive_failures=consecutive)
            if observation['status'] in {'ok', 'dated_index'}:
                row['last_current_at'] = checked
            elif not changed and old.get('last_current_at'):
                row['last_current_at'] = old['last_current_at']
            if failed and consecutive >= 3:
                row['retry_after'] = (at(checked) + timedelta(hours=min(24, 8 * 2**min(consecutive-3, 2)))).isoformat(timespec='seconds')
            sources[key] = row
    counts = dict(Counter(row['status'] for row in sources.values()))
    return dict(schema_version=1, generated_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                counts=counts, current_timestamp_sources=counts.get('ok', 0),
                current_date_only_sources=counts.get('dated_index', 0), sources=sources,
                notice='Latest recorded discovery evidence, not permanent availability or fact verification. Date-only sources do not prove exact 72-hour freshness. Three failed attempts back off for 8/16/24 hours; explicit force-check remains available.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    path = args.root / 'data/source-health.json'
    previous = json.loads(path.read_text('utf-8')) if path.exists() else {}
    reports = [json.loads(p.read_text('utf-8')) for p in (args.root/'data/discovery-health').glob('*.json')]
    result = merge_health(previous, reports)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(dict(source_counts=result['counts'], model_calls=0), ensure_ascii=False))
