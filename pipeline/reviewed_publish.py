"""Publish explicit editorial approvals and retain idempotent audit receipts."""

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

try:
    from .publisher import validate
    from .news_history import validate_history, validate_history_enrichment
    from .auto_editor import validate_automated_review
except ImportError:
    from publisher import validate
    from news_history import validate_history, validate_history_enrichment
    from auto_editor import validate_automated_review

ROOT = Path(__file__).resolve().parents[1]


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def aware(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Audit timestamps must include a timezone')
    return parsed


def delay(start, end):
    if not start:
        return None
    seconds = (aware(end) - aware(start)).total_seconds()
    if seconds < 0:
        raise ValueError('Audit timestamps are out of order')
    return seconds


def input_fingerprints(raw):
    """Preserve immutable JSON across Git's LF/CRLF checkout conversion.

    Read legacy byte hashes too. Escaped newlines inside string values are not
    changed, and any substantive JSON edit still invalidates the receipt.
    """
    normalized = raw.replace(b'\r\n', b'\n')
    canonical = sha256(normalized).hexdigest()
    return canonical, {canonical, sha256(raw).hexdigest(),
                       sha256(normalized.replace(b'\n', b'\r\n')).hexdigest()}


def publish_directory(data_root, inputs, now, apply=False):
    index_path = data_root / 'index.json'
    alias_path = data_root / 'event-aliases.json'
    aliases = json.loads(alias_path.read_text(encoding='utf-8')) if alias_path.exists() else {}
    days = json.loads(index_path.read_text(encoding='utf-8'))
    archives = {day: json.loads((data_root / f'{day}.json').read_text(encoding='utf-8')) for day in days}
    identities = {}
    for day, archive in archives.items():
        for row in archive['items']:
            if row['event_id'] in identities:
                raise ValueError('Duplicate public event ID: ' + row['event_id'])
            identities[row['event_id']] = (day, row)
    receipts, changed_days, reviewed_ids = [], set(), set()
    result = {'added': 0, 'updated': 0, 'history_enriched': 0, 'skipped_bundles': 0, 'apply': apply, 'receipts': []}
    for path in sorted(inputs.glob('*.json')):
        raw = path.read_bytes()
        fingerprint, compatible_hashes = input_fingerprints(raw)
        receipt_path = data_root / 'publication' / path.name
        if receipt_path.exists():
            previous = json.loads(receipt_path.read_text(encoding='utf-8'))
            if previous['input_hash'] not in compatible_hashes:
                raise ValueError('A published approval is immutable; create a new approval file')
            result['skipped_bundles'] += 1
            continue
        bundle = json.loads(raw)
        if bundle.get('decision') != 'approved' or not bundle.get('reviewed_by') or not bundle.get('items'):
            raise ValueError(path.name + ': explicit approval, reviewer and nonempty items required')
        reviewed_at = bundle.get('reviewed_at')
        if not reviewed_at:
            raise ValueError('reviewed_at required')
        delay(reviewed_at, now)
        events = []
        for item in bundle['items']:
            identity = item['event_id']
            if identity in aliases:
                raise ValueError('Merged duplicate ID; update canonical event ' + aliases[identity])
            old_day, old = identities.get(identity, (None, None))
            history_patch = item.get('change_kind') == 'history_enrichment' and 'history_review' in item
            candidate = {**item, 'reviewed_by': bundle['reviewed_by']}
            local_review_date = aware(reviewed_at).astimezone(timezone(timedelta(hours=8))).date()
            if history_patch:
                errors = validate_history_enrichment(bundle, item, old, local_review_date)
            else:
                errors = validate(candidate)
                errors.extend(validate_history(item, local_review_date))
                errors.extend(validate_automated_review(bundle, item))
                if candidate.get('verification') not in {'A', 'B'}:
                    errors.append('only verified A/B evidence approvals may publish')
                if candidate.get('display_level', 'B') not in {'A', 'B'}:
                    errors.append('reserve and excluded events cannot publish')
            if errors:
                raise ValueError(path.name + ': ' + '; '.join(errors))
            if identity in reviewed_ids:
                raise ValueError('Same event appears in multiple unprocessed approvals')
            reviewed_ids.add(identity)
            if old_day and not history_patch and old['time'] != item['time']:
                raise ValueError('An update must retain the original event date')
            day = old_day or item['time']
            if datetime.fromisoformat(day).date() > local_review_date:
                raise ValueError('A future occurrence cannot be published as current news')
            hidden = {'reviewed_by', 'evidence_notes', 'first_discovered_at', 'source_published_at', 'candidate_ids', 'lead_versions'}
            published = ({**old, 'history': item['history']} if history_patch else
                         {**(old or {}), **{k: v for k, v in item.items() if k not in hidden}})
            if not old:
                # Site publication time is distinct from source and event dates.
                published['published_at'] = now
            updates = list((old or {}).get('updates', []))
            kind = item.get('change_kind', 'substantive_update') if old else 'new_record'
            if kind not in {'new_record', 'substantive_update', 'claim_revision', 'history_enrichment'}:
                raise ValueError('Unsupported editorial change kind')
            updates.append({'at': reviewed_at, 'kind': kind,
                            'note': ('仅补充经来源核对的历史背景；当前新闻事实及证据等级未重审或改写。' if history_patch
                                     else '来源及关键事实经编辑审核后入库。')})
            published['updates'] = updates
            archive = archives.setdefault(day, {'items': []})
            archive['items'] = [r for r in archive['items'] if r['event_id'] != identity] + [published]
            identities[identity] = (day, published)
            changed_days.add(day)
            result['history_enriched' if history_patch else ('updated' if old else 'added')] += 1
            events.append({'event_id': identity, 'archive_date': day, 'previous_record': old,
                           'change_kind': kind,
                           'source_published_at': item.get('source_published_at'),
                           'first_discovered_at': item.get('first_discovered_at'),
                           'reviewed_at': reviewed_at, 'stored_at': now,
                           'review_to_store_seconds': delay(reviewed_at, now),
                           'source_to_store_seconds': delay(item.get('source_published_at'), now),
                           'discovery_to_review_seconds': delay(item.get('first_discovered_at'), reviewed_at),
                           'candidate_ids': item.get('candidate_ids', []), 'evidence_notes': item['evidence_notes']})
        receipt = {'input_file': path.name, 'input_hash': fingerprint, 'reviewed_by': bundle['reviewed_by'],
                   'stored_at': now, 'events': events, 'deployment': 'not_yet_verified'}
        receipts.append((receipt_path, receipt))
        result['receipts'].append(receipt_path.name)
    # Validate the complete batch before touching public archives.
    if apply and receipts:
        for day in sorted(changed_days):
            write_json(data_root / f'{day}.json', archives[day])
        write_json(index_path, sorted(archives, reverse=True))
        for path, receipt in receipts:
            write_json(path, receipt)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'data')
    parser.add_argument('--input', type=Path, default=ROOT / 'data/reviewed')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    print(json.dumps(publish_directory(args.data, args.input, datetime.now(timezone.utc).isoformat(timespec='seconds'), args.apply), ensure_ascii=False))
