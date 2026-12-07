"""Apply explicit, version-checked duplicate merges without approving new facts."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
try:
    from .reviewed_publish import write_json, input_fingerprints, aware
except ImportError:
    from reviewed_publish import write_json, input_fingerprints, aware


def record_hash(row):
    return sha256(json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def merge_directory(data, inputs, apply=False):
    days = json.loads((data / 'index.json').read_text(encoding='utf-8'))
    archives = {day: json.loads((data / (day + '.json')).read_text(encoding='utf-8')) for day in days}
    records = {r['event_id']: (day, r) for day, report in archives.items() for r in report['items']}
    alias_path = data / 'event-aliases.json'
    aliases = json.loads(alias_path.read_text(encoding='utf-8')) if alias_path.exists() else {}
    audits, changed = [], set()
    result = dict(merged=0, skipped=0, apply=apply)
    for path in sorted(inputs.glob('*.json')):
        raw = path.read_bytes(); digest, compatible = input_fingerprints(raw)
        output = data / 'event-merge-runs' / path.name
        if output.exists():
            if json.loads(output.read_text(encoding='utf-8'))['input_hash'] not in compatible:
                raise ValueError('Merge request is immutable; use a new file')
            result['skipped'] += 1
            continue
        request = json.loads(raw)
        allowed = {'target_event_id', 'duplicate_event_id', 'target_hash', 'duplicate_hash',
                   'reviewed_by', 'reviewed_at', 'reason'}
        if set(request) != allowed or not all(request.values()):
            raise ValueError('Only explicit merge identities, version hashes and actual review are allowed')
        if aware(request['reviewed_at']) > datetime.now(timezone.utc):
            raise ValueError('Merge review cannot be in the future')
        target, duplicate = request['target_event_id'], request['duplicate_event_id']
        if target == duplicate or target in aliases or duplicate in aliases:
            raise ValueError('Merge requires two current distinct canonical records')
        if target not in records or duplicate not in records:
            raise ValueError('Both merge records must already be public')
        day, first = records[target]; other_day, second = records[duplicate]
        if record_hash(first) != request['target_hash'] or record_hash(second) != request['duplicate_hash']:
            raise ValueError('Public record changed; re-read both records and submit a new review')
        if any(first.get(k) != second.get(k) for k in ('time', 'region', 'category')):
            raise ValueError('Merge dates, regions and categories must agree')
        if first.get('verification') not in {'A', 'B'} or second.get('verification') not in {'A', 'B'}:
            raise ValueError('Only existing reviewed public records may merge')
        if aware(first['published_at']) > aware(second['published_at']):
            raise ValueError('Retain the first published identity')
        first_urls = {s['url'] for s in first.get('sources', [])}
        if not first_urls.intersection(s['url'] for s in second.get('sources', [])):
            raise ValueError('No shared specific evidence URL; cannot apply this limited merge')
        merged = {**first, 'sources': list(first['sources']),
                  'updates': list(first.get('updates', [])),
                  'merged_event_ids': list(first.get('merged_event_ids', [])) + [duplicate]}
        for source in second['sources']:
            if source['url'] not in {s['url'] for s in merged['sources']}:
                merged['sources'].append(source)
        merged['updates'].append(dict(at=request['reviewed_at'], kind='duplicate_merge',
                                      note='合并同一事件的重复条目与来源，保留首次编号、日期及事实表述。'))
        archives[day]['items'] = [merged if r['event_id'] == target else r for r in archives[day]['items']]
        archives[other_day]['items'] = [r for r in archives[other_day]['items'] if r['event_id'] != duplicate]
        records[target] = (day, merged); del records[duplicate]
        aliases[duplicate] = target
        # Keep aliases flat so older article links continue to resolve after later merges.
        aliases = {key: target if value == duplicate else value for key, value in aliases.items()}
        changed.update([day, other_day])
        audits.append((output, dict(input_hash=digest, request=request, previous_target=first,
                                     duplicate_record=second, processed_at=datetime.now(timezone.utc).isoformat(timespec='seconds'))))
        result['merged'] += 1
    # Do not touch public files until every request has passed the version checks.
    if apply and audits:
        for day in changed:write_json(data / (day + '.json'), archives[day])
        write_json(alias_path, aliases)
        for output, audit in audits:write_json(output, audit)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parents[1]
    parser.add_argument('--data', type=Path, default=root / 'data')
    parser.add_argument('--input', type=Path, default=root / 'data/event-merges')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    print(json.dumps(merge_directory(args.data, args.input, args.apply)))
