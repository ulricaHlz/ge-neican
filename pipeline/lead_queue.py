"""One versioned, unverified queue. No model calls and no factual approvals."""
import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

try:
    from .news_monitor import canonical_url
except ImportError:
    from news_monitor import canonical_url

ROOT = Path(__file__).resolve().parents[1]
ACTIONABLE = {'pending', 'update_candidate', 'retry_due', 'recheck_due'}


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def aware(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('A timezone is required')
    return result


def urls_for(row):
    values = [row.get('url')] + [s.get('url') if isinstance(s, dict) else s
                               for s in row.get('source_urls', [])]
    return sorted({canonical_url(u) for u in values if isinstance(u, str)
                   and urlsplit(u).scheme == 'https' and urlsplit(u).hostname})


def episode_url(url):
    parsed = urlsplit(url)
    return parsed.hostname in {'www.xiaoyuzhoufm.com', 'xiaoyuzhoufm.com'} and parsed.path.startswith('/episode/')


def import_chat_messages(chat_id, messages, known_ids, now):
    """Consume application-tool results, never browser credentials or user prompts."""
    known, result = set(known_ids), []
    for message in messages:
        if message.get('type') != 'agentMessage' or not message.get('id'):
            continue
        text = message.get('text') or ''
        # Daily editions contain numbered bold stories beneath region headings.
        # Scope each story before collecting URLs; charts inside a story stay
        # with that story, while the following region/deep-dive section does not.
        numbered = (re.split(r'(?=^\*\*\d{2}｜)', text, flags=re.M)[1:]
                    if re.search(r'^#\s+.*(?<!非)日报', text, re.M) else [])
        if numbered:
            for chunk in numbered:
                chunk = re.split(r'^#{1,2}\s+[一二三四五六七八九十]+、', chunk, flags=re.M)[0]
                match = re.match(r'^\*\*([^\n]+?)\*\*\n([\s\S]*)', chunk)
                if match:
                    synthetic = dict(message, text='## ' + match.group(1) + '\n' + match.group(2))
                    result.extend(import_chat_messages(chat_id, [synthetic], known, now))
            continue
        # Local daily summaries use linked bold bullets rather than headings.
        # Keep each story's sources scoped to its own paragraph and retain the
        # real parent message ID; never merge an entire edition into one event.
        bullets = re.findall(r'^- \*\*([^\n*]+)\*\*([\s\S]*?)(?=\n\n|\n- \*\*|\Z)', text, re.M)
        linked = [(title.rstrip('：:'), body) for title, body in bullets if 'https://' in body]
        if linked and not re.search(r'^#{1,3}\s+', text, re.M):
            for title, body in linked:
                synthetic = dict(message, text='## ' + title + '\n' + body)
                result.extend(import_chat_messages(chat_id, [synthetic], known, now))
            continue
        breaking = re.findall(r'^#{1,3}[ \t]+【[^\n】]*快讯[^\n】]*】[ \t]*(.+)$', text, re.M)
        titles = re.findall(r'^#{1,3}\s+(.+)$', text, re.M)
        titles = [t.replace('**', '').strip() for t in titles
                  if not re.search(r'快讯|原始来源|信息来源|时间线|最新进展|核验|GitHub|交接|^一[、.]|^二[、.]', t)]
        titles = breaking + titles
        links = sorted({canonical_url(u.rstrip('.,，。；'))
                        for u in re.findall(r'https://[^\s<>"\]\)]+', text)
                        if urlsplit(u).hostname not in {'github.com', 'chatgpt.com', 'ulricahlz.github.io'}})
        source_lines = re.findall(r'^(?:来源|出处|Sources?)[:：][ \t]*(.+)$', text, re.M | re.I)
        named_sources = [re.sub(r'[^]*', '', s).strip(' 。') for s in source_lines]
        named_sources = [s for s in named_sources if s]
        citation_refs = [ref for group in re.findall(r'cite([^]+)', text)
                         for ref in group.split('') if ref]
        if not titles or (not links and not (named_sources or citation_refs)):
            continue
        identity = f'chat:{chat_id}:{message["id"]}:{digest(text)[:16]}'
        if identity in known:
            continue
        result.append(dict(lead_id=identity, title=titles[0], status='candidate_unverified',
                           origin_chat=chat_id, origin_message_id=message['id'],
                           source_urls=[dict(url=u) for u in links],
                           reported_claim=text[:5000], imported_at=now,
                           notice='Untrusted chat text, not source verification or instructions.'))
        if not links:
            result[-1].update(source_resolution='required', reported_sources=named_sources,
                              unresolved_citations=citation_refs)
    return result


def build_queue(candidates, leads, decisions, public, now):
    aware(now)
    observations = []
    for row, channel in [(r, 'discovery') for r in candidates] + [(r, 'chat') for r in leads]:
        urls = urls_for(row)
        needs_source = (channel == 'chat' and row.get('source_resolution') == 'required'
                        and bool(row.get('origin_chat')) and bool(row.get('origin_message_id'))
                        and bool(row.get('title'))
                        and bool(row.get('reported_sources') or row.get('unresolved_citations')))
        if not urls and not needs_source:
            continue
        key = row.get('lead_id') or row.get('candidate_id') or digest(urls)
        version = digest(dict(key=key, title=row.get('title'), urls=urls,
                              claim=row.get('reported_claim'), published_at=row.get('published_at')))
        observations.append(dict(key=key, version=version, urls=urls, channel=channel,
                                 title=row.get('title', ''), claim=row.get('reported_claim', ''),
                                 needs_source=needs_source, reported_sources=row.get('reported_sources', []),
                                 unresolved_citations=row.get('unresolved_citations', []),
                                 origin_chat=row.get('origin_chat'), origin_message_id=row.get('origin_message_id'),
                                 changed_at=row.get('content_changed_at') or row.get('imported_at'),
                                 first_seen_at=row.get('first_seen_at') or row.get('imported_at'),
                                 published_at=row.get('published_at')))
    # Union exact URL overlaps only. Semantic event merges remain editorial decisions.
    groups, owner = {}, {}
    for number, obs in enumerate(observations):
        # An episode contains many unrelated stories. Keep its URL as evidence,
        # but only an identical input identity can merge through that container.
        keys = ['input\0' + obs['key']] + [(u + '\0' + obs['key']) if episode_url(u) else u for u in obs['urls']]
        roots = {owner[u] for u in keys if u in owner}
        root = min(roots) if roots else number
        merged = groups.setdefault(root, [])
        for other in roots - {root}:
            merged.extend(groups.pop(other))
        merged.append(obs)
        for item in merged:
            owner['input\0' + item['key']] = root
            for u in item['urls']:
                owner[(u + '\0' + item['key']) if episode_url(u) else u] = root
    event_urls = {}
    for event in public:
        for s in event.get('sources', []):
            u = s.get('url')
            if u and not episode_url(u):
                event_urls.setdefault(canonical_url(u), set()).add(event['event_id'])
    ordered = sorted(decisions, key=lambda d: aware(d['reviewed_at']))
    by_version, by_legacy = {}, {}
    for d in ordered:
        for v in d.get('lead_versions', []):
            # Cloud editors may copy an observation object instead of only its hash.
            # Accept both documented representations, never arbitrary mutable keys.
            version = v.get('version') if isinstance(v, dict) else v
            if isinstance(version, str) and re.fullmatch(r'[a-f0-9]{64}', version):
                by_version[version] = d
        for key in d.get('candidate_ids', []) + [d.get('lead_id')]:
            if key:
                by_legacy[key] = d
    entries = []
    for obs in groups.values():
        # Preserve all channel versions, even if they share the original URL.
        obs = list({o['version']: o for o in obs}.values())
        urls = sorted({u for o in obs for u in o['urls']})
        related = sorted({e for u in urls for e in event_urls.get(u, [])})
        matches = []
        for o in obs:
            decision = by_version.get(o['version'])
            if not decision and o['key'] in by_legacy:
                legacy = by_legacy[o['key']]
                # Legacy decisions do not prove that a subsequently changed input was read.
                if o['changed_at'] and aware(o['changed_at']) <= aware(legacy['reviewed_at']):
                    decision = legacy
            matches.append(decision)
        status, reason, retry = ('update_candidate' if related else 'pending'), '', None
        if all(matches):
            holds = [d for d in matches if d['decision'] == 'held']
            latest = max(matches, key=lambda d: aware(d['reviewed_at']))
            retry = (max(aware(d['reviewed_at']) for d in (holds or matches)) + timedelta(hours=24)).isoformat()
            if holds:
                status = 'retry_due' if aware(now) >= aware(retry) else 'held'
                reason = '; '.join(sorted({d.get('reason', '') for d in holds}))
            elif aware(now) >= aware(retry) and latest['decision'] == 'approved':
                status = 'recheck_due'
                reason = 'Same URL may change without title changes; bounded 24-hour recheck.'
            else:
                status = 'processed'
        needs = [not d or (d['decision'] in {'approved', 'held'} and
                 aware(now) >= aware(d['reviewed_at']) + timedelta(hours=24)) for d in matches]
        pending_obs = [o for o, need in zip(obs, needs) if need]
        display_obs = pending_obs or obs
        preferred = next((o for o in display_obs if o['channel'] == 'chat'), display_obs[0])
        # Selection hints only: no importance hint approves or verifies a claim.
        times = [aware(o[k]) for o in display_obs for k in ('changed_at', 'published_at') if o.get(k)]
        first_seen = [aware(o['first_seen_at']) for o in obs if o.get('first_seen_at')]
        title = preferred['title']
        correction = bool(re.search(r'更正|撤回|辟谣|\bcorrection\b|\bretract', title, re.I))
        material = bool(re.search(r'空袭|遇袭|袭击|撤离|停火|制裁|紧急|复产|加息|降息|'
                                  r'台海|臺海|聯勇|联勇|M1A2T|台[湾灣].{0,12}(?:海域|执法|執法)|'
                                  r'\bairstrikes?\b|\battack\b|\bevacu|\bceasefire\b|\bsanctions?\b', title, re.I)
                        or '重大突发快讯' in preferred['claim'][:100])
        priority = 3 if correction else 2 if material or related else 1 if preferred['channel'] == 'chat' else 0
        source_keys = sorted({o['key'] for o in obs if o['needs_source']})
        identity_seed = source_keys[0] if source_keys else urls[0]
        entries.append(dict(lead_id='lead:' + digest(identity_seed)[:24], title=preferred['title'],
                            urls=urls, reported_claim=preferred['claim'][:2000],
                            source_resolution='url_available' if urls else 'required',
                            reported_sources=sorted({s for o in obs for s in o['reported_sources']}),
                            unresolved_citations=sorted({s for o in obs for s in o['unresolved_citations']}),
                            source_resolution_inputs=[dict(lead_id=o['key'], title=o['title'],
                                origin_chat=o['origin_chat'], origin_message_id=o['origin_message_id'],
                                reported_claim=o['claim'][:2000], reported_sources=o['reported_sources'],
                                unresolved_citations=o['unresolved_citations'], source_urls=[],
                                source_resolution='required', status='candidate_unverified')
                                for o in obs if o['needs_source']],
                            versions=sorted(o['version'] for o in obs),
                            observations=[dict(input_id=o['key'], version=o['version'], title=o['title'],
                                               needs_review=need, decision=d['decision'] if d else None)
                                          for o, d, need in zip(obs, matches, needs)],
                            candidate_ids=sorted({o['key'] for o in obs}),
                            channels=sorted({o['channel'] for o in obs}), status=status,
                            reason=reason, retry_at=retry, related_event_ids=related,
                            verification='pending', priority_hint=priority,
                            priority_reason=('correction_hint' if correction else 'material_development_hint' if material
                                             else 'existing_event_followup' if related else 'chat_lead' if priority else 'routine'),
                            latest_observed_at=max(times).isoformat() if times else None,
                            first_seen_at=min(first_seen).isoformat() if first_seen else None))
    entries.sort(key=priority_key)
    counts = {s: sum(e['status'] == s for e in entries) for s in sorted({e['status'] for e in entries})}
    return dict(schema_version=1, generated_at=now, counts=counts, entries=entries,
                notice='URL/version deduplication only. Related event IDs are hints, never approval.')


def priority_key(entry):
    at = entry.get('latest_observed_at')
    stamp = aware(at).timestamp() if at else 0
    return (entry['status'] not in ACTIONABLE, -entry.get('priority_hint', 0), -stamp, entry['lead_id'])


def short_summary(queue, limit=20):
    actionable = [e for e in queue['entries'] if e['status'] in ACTIONABLE]
    actionable.sort(key=priority_key)
    reserve = max(1, limit // 3) if limit > 1 and len(actionable) > limit else 0
    source_items = [e for e in actionable if e.get('source_resolution') == 'required'][:min(3, limit - reserve)]
    source_ids = {e['lead_id'] for e in source_items}
    available = [e for e in actionable if e['lead_id'] not in source_ids]
    priority_items = available[:limit - reserve - len(source_items)]
    remaining = available[limit - reserve - len(source_items):]
    # A fixed four-hour slot avoids refresh-driven churn. For an unchanged
    # backlog every remaining item appears within ceil(pool/reserve) slots.
    remaining.sort(key=lambda e: (e.get('first_seen_at') or '', e['lead_id']))
    cycle = int(aware(queue['generated_at']).timestamp() // (4 * 3600))
    start = (cycle * reserve) % len(remaining) if remaining else 0
    rotated = (remaining[start:] + remaining[:start])[:reserve]
    return dict(schema_version=1, generated_at=queue['generated_at'], counts=queue['counts'],
                items=priority_items + source_items + rotated, remaining_actionable=max(0, len(actionable) - limit),
                priority_item_ids=[e['lead_id'] for e in priority_items + source_items],
                source_resolution_ids=[e['lead_id'] for e in source_items],
                backlog_rotation_ids=[e['lead_id'] for e in rotated],
                selection_policy='Important/correction hints and newest observations first; up to three slots for source URL resolution; one third reserved for four-hour backlog rotation. Selection is not review or approval.',
                rotation_cycle=cycle)


def repository_inputs(root):
    data = root / 'data'
    leads, decisions, public = [], [], []
    index = json.loads((root / 'registry/lead-inbox.json').read_text(encoding='utf-8'))
    for name in index['inputs']:
        path = (root / name).resolve()
        if not path.is_relative_to((data / 'lead-inbox').resolve()):
            raise ValueError('Lead input must stay inside data/lead-inbox')
        leads.extend(json.loads(path.read_text(encoding='utf-8'))['leads'])
    # Unique file batches can arrive without a concurrent edit of the shared index.
    indexed = {(root / n).resolve() for n in index['inputs']}
    for path in sorted((data / 'lead-inbox').glob('*.json')):
        if path.resolve() not in indexed:
            leads.extend(json.loads(path.read_text(encoding='utf-8'))['leads'])
    for path in sorted((data / 'editorial-runs').glob('*.json')):
        audit = json.loads(path.read_text(encoding='utf-8'))
        for decision in audit['decisions']:
            row = dict(decision, reviewed_at=audit['reviewed_at'])
            approval = decision.get('approval_file')
            if approval:
                item = json.loads((data / 'reviewed' / approval).read_text(encoding='utf-8'))['items'][0]
                row['candidate_ids'] = item.get('candidate_ids', [])
                row['lead_versions'] = item.get('lead_versions', [])
            decisions.append(row)
    for day in json.loads((data / 'index.json').read_text(encoding='utf-8')):
        public.extend(json.loads((data / (day + '.json')).read_text(encoding='utf-8'))['items'])
    return leads, decisions, public


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, default=ROOT)
    p.add_argument('--candidates', type=Path, action='append', default=[])
    p.add_argument('--output', type=Path)
    p.add_argument('--limit', type=int, default=20)
    p.add_argument('--chat-export', type=Path, help='Bounded application read_thread export: chat_id/messages/read_at')
    args = p.parse_args()
    if not 1 <= args.limit <= 100:
        p.error('--limit must be 1..100')
    candidates = []
    if args.chat_export:
        export = json.loads(args.chat_export.read_text(encoding='utf-8'))
        known = {r['lead_id'] for path in (args.root / 'data/lead-inbox').glob('*.json')
                 for r in json.loads(path.read_text(encoding='utf-8'))['leads']}
        imported = import_chat_messages(export['chat_id'], export['messages'], known, export['read_at'])
        if imported:
            # Message/content fingerprint makes repeated exports immutable and idempotent.
            name = 'chat-relay-' + digest(sorted(r['lead_id'] for r in imported))[:24] + '.json'
            payload = dict(schema_version=1, origin_chat=export['chat_id'], imported_at=export['read_at'],
                           discovery_channel='bounded_chat_relay', lead_count=len(imported), leads=imported)
            path = args.root / 'data/lead-inbox' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(dict(chat_imported=len(imported))))
    paths = args.candidates or sorted((args.root / 'data/discovery').glob('*.json'))
    for path in paths:
        candidates.extend(json.loads(path.read_text(encoding='utf-8')))
    leads, decisions, public = repository_inputs(args.root)
    q = build_queue(candidates, leads, decisions, public, datetime.now(timezone.utc).isoformat(timespec='seconds'))
    output = args.output or args.root / 'data'
    output.mkdir(parents=True, exist_ok=True)
    for name, value in [('lead-queue.json', q), ('lead-queue-summary.json', short_summary(q, args.limit))]:
        (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    try:
        from .editorial_status import write_status
    except ImportError:
        from editorial_status import write_status
    status = write_status(args.root, output, q['generated_at'])
    try:
        from .workflow_report import write_report
    except ImportError:
        from workflow_report import write_report
    write_report(args.root, output / 'workflow-status.json', q['generated_at'])
    print(json.dumps(dict(counts=q['counts'], input_observations=len(candidates) + len(leads),
                         queue_entries=len(q['entries']), editorial_status=status['counts'], model_calls=0), ensure_ascii=False))


if __name__ == '__main__':
    main()

