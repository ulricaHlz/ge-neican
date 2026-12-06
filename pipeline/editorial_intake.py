"""Turn one durable model handoff into gated approvals and per-lead decisions.

This does not discover or fact-check news. It never approves a held lead and never
weakens reviewed_publish's evidence gates. Each bad approval is held separately.
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

try:
    from .reviewed_publish import aware, input_fingerprints, publish_directory, write_json
except ImportError:
    from reviewed_publish import aware, input_fingerprints, publish_directory, write_json

ROOT = Path(__file__).resolve().parents[1]


def ingest_directory(data, inbox, now, apply=False):
    result = dict(approved=0, held=0, rejected=0, skipped=0, apply=apply)
    writes = []
    seen = set()
    for source in sorted(inbox.glob('*.json')):
        raw = source.read_bytes()
        fingerprint, compatible_hashes = input_fingerprints(raw)
        output = data / 'editorial-runs' / source.name
        if output.exists():
            audit = json.loads(output.read_text(encoding='utf-8'))
            if audit['input_hash'] not in compatible_hashes:
                raise ValueError('Processed editorial input is immutable; use a new filename')
            result['skipped'] += 1
            continue
        run = json.loads(raw)
        if not run.get('run_id') or not run.get('reviewed_by'):
            raise ValueError('run_id and actual automated reviewed_by required')
        reviewed_at = run.get('reviewed_at')
        if not reviewed_at or aware(reviewed_at) > aware(now):
            raise ValueError('Actual, non-future reviewed_at required')
        for key in ('approved', 'held', 'rejected'):
            if not isinstance(run.get(key), list):
                raise ValueError(key + ' must be an explicit list, including when empty')
        if not any(run[k] for k in ('approved', 'held', 'rejected')) and not run.get('coverage_notes'):
            raise ValueError('An empty run requires actual coverage and no-publication reason')
        decisions = []
        for status in ('held', 'rejected'):
            for lead in run[status]:
                if not isinstance(lead, dict) or not all(lead.get(k) for k in ('lead_id', 'title', 'reason')):
                    raise ValueError('Every held/rejected lead requires lead_id, title and actual reason')
                decisions.append({**lead, 'decision': status})
                result[status] += 1
        for item in run['approved']:
            identity = item.get('event_id') if isinstance(item, dict) else None
            name = 'editorial-' + sha256((source.name + ':' + str(identity)).encode()).hexdigest()[:24] + '.json'
            bundle = dict(decision='approved', editor_mode='automated',
                          reviewed_by=run['reviewed_by'], reviewed_at=reviewed_at, items=[item])
            try:
                if not identity or identity in seen:
                    raise ValueError('Missing or duplicate event ID in pending editorial runs')
                # Reuse the complete real publisher as a side-effect-free preflight,
                # including original-date, timestamp, history and independent-origin gates.
                with TemporaryDirectory() as temporary:
                    path = Path(temporary)
                    write_json(path / name, bundle)
                    publish_directory(data, path, now, apply=False)
                seen.add(identity)
            except (ValueError, TypeError, KeyError, AttributeError) as error:
                decisions.append(dict(lead_id=identity or 'invalid-approval',
                                      title=item.get('title', 'Invalid approval') if isinstance(item, dict) else 'Invalid approval',
                                      decision='held', reason='Publication gate: ' + str(error)))
                result['held'] += 1
                continue
            history_patch = item.get('change_kind') == 'history_enrichment' and 'history_review' in item
            old_title = next((row['title'] for day in json.loads((data / 'index.json').read_text(encoding='utf-8'))
                              for row in json.loads((data / (day + '.json')).read_text(encoding='utf-8'))['items']
                              if row['event_id'] == identity), identity) if history_patch else None
            review = item['history_review'] if history_patch else item['editorial_review']
            decisions.append(dict(lead_id=identity, title=old_title if history_patch else item['title'], decision='approved',
                                  reason=review['value_rationale'], approval_file=name))
            writes.append((data / 'reviewed' / name, bundle))
            result['approved'] += 1
        audit = dict(run_id=run['run_id'], input_file=source.name, input_hash=fingerprint,
                     reviewed_by=run['reviewed_by'], reviewed_at=reviewed_at, processed_at=now,
                     coverage_notes=run.get('coverage_notes', ''), decisions=decisions,
                     publication='not_yet_verified')
        writes.append((output, audit))
    # Validate all envelopes before writing any approval or audit file.
    if apply:
        for path, payload in writes:
            write_json(path, payload)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'data')
    parser.add_argument('--input', type=Path, default=ROOT / 'data/editorial-inbox')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    print(json.dumps(ingest_directory(args.data, args.input,
                                     datetime.now(timezone.utc).isoformat(timespec='seconds'), args.apply),
                     ensure_ascii=False))
