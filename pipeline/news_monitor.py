"""Low-cost source discovery. No model calls, factual verification or publication."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def canonical_url(url):
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith('utm_') and k.lower() not in {'fbclid', 'gclid'}]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, urlencode(query), ''))


def stamp(value):
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (AttributeError, ValueError):
        try:
            value = re.sub(r'\b(CET|CEST)$', lambda m: {'CET': '+0100', 'CEST': '+0200'}[m.group()], value) if isinstance(value, str) else value
            result = parsedate_to_datetime(value)
        except (TypeError, ValueError, AttributeError):
            return None
    return result.astimezone(timezone.utc).isoformat() if result.tzinfo else None


def clean(text):
    return ' '.join(unescape(re.sub(r'<[^>]*>', ' ', text or '')).split())


def candidate(source, title, url, published=None):
    url = canonical_url(urljoin(source['url'], url))
    if urlsplit(url).scheme != 'https' or not clean(title):
        return None
    row = {'candidate_id': sha256(url.encode()).hexdigest(), 'url': url, 'title': clean(title),
           'source_id': source['id'], 'source_name': source.get('name', source['id']),
           'channel_region': source['region'], 'published_at': stamp(published), 'verification': 'pending'}
    if not row['published_at'] and source.get('url_date_pattern') and source.get('url_date_format'):
        match = re.search(source['url_date_pattern'], urlsplit(url).path)
        if match:
            try:
                row.update(source_date=datetime.strptime(match.group(1), source['url_date_format']).date().isoformat(),
                           date_precision='day', date_basis='url_path')
            except (ValueError, IndexError):
                pass
    return row


def parse_feed(raw, source):
    root = ET.fromstring(raw)
    if root.tag.rsplit('}', 1)[-1] not in {'rss', 'feed', 'RDF'}:
        raise ValueError('Expected RSS or Atom document, received another XML/HTML page')
    local = lambda tag: tag.rsplit('}', 1)[-1]
    result = []
    for entry in root.iter():
        if local(entry.tag) not in {'item', 'entry'}:
            continue
        values = {}
        for child in entry:
            key = local(child.tag)
            if key == 'link' and child.attrib.get('rel', 'alternate') == 'alternate':
                values['link'] = child.attrib.get('href') or child.text
            elif key in {'title', 'pubDate', 'published', 'updated', 'date'}:
                values[key] = ''.join(child.itertext())
        row = candidate(source, values.get('title'), values.get('link') or '',
                        values.get('pubDate') or values.get('published') or values.get('updated') or values.get('date'))
        if row and values.get('link'):
            result.append(row)
    return result


class IndexParser(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.source, self.href, self.text, self.rows = source, None, [], []
        self.heading, self.heading_text = False, []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.href = dict(attrs).get('href')
            self.text = []
            self.heading_text = []
        if tag in {'h1','h2','h3','h4','h5','h6'} and self.href:
            self.heading = True

    def handle_data(self, data):
        if self.href:
            self.text.append(data)
            if self.heading:
                self.heading_text.append(data)

    def handle_endtag(self, tag):
        if tag in {'h1','h2','h3','h4','h5','h6'}:
            self.heading = False
        if tag != 'a' or not self.href:
            return
        url = urljoin(self.source['url'], self.href)
        title = clean(' '.join(self.heading_text or self.text))
        if (urlsplit(url).hostname == urlsplit(self.source['url']).hostname and
                re.search(self.source['link_pattern'], url) and
                title.lower() not in {t.lower() for t in self.source.get('exclude_titles', [])}):
            row = candidate(self.source, title, url)
            if row:
                self.rows.append(row)
        self.href = None


class CardParser(HTMLParser):
    """Use only configured article containers; never leak one card's date to another."""
    VOID = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}

    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.source, self.depth, self.parts, self.cards = source, 0, [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        match = ((self.source.get('card_tag') == tag) or
                 (self.source.get('card_class') in attrs.get('class', '').split()))
        if self.depth or match:
            self.parts.append(self.get_starttag_text())
            if tag not in self.VOID:
                self.depth += 1

    def handle_startendtag(self, tag, attrs):
        if self.depth:
            self.parts.append(self.get_starttag_text())

    def handle_data(self, data):
        if self.depth:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if self.depth and tag not in self.VOID:
            self.parts.append('</' + tag + '>')
            self.depth -= 1
            if not self.depth:
                self.cards.append(''.join(self.parts))
                self.parts = []


def parse_index(raw, source):
    text = raw.decode('utf-8', errors='replace')
    if not (source.get('card_tag') or source.get('card_class')):
        parser = IndexParser(source)
        parser.feed(text)
        return parser.rows
    cards = CardParser(source)
    cards.feed(text)
    rows = []
    for card in cards.cards:
        parser = IndexParser(source)
        parser.feed(card)
        explicit = re.search(r'<time\b[^>]*\bdatetime=["\']([^"\']+)', card, re.I)
        published = stamp(explicit.group(1)) if explicit else None
        day = None
        if explicit and not published:
            try:
                day = datetime.strptime(explicit.group(1)[:10], '%Y-%m-%d').date().isoformat()
            except ValueError:
                pass
        if not published and not day and source.get('card_date_format'):
            date_text = re.search(source.get('card_date_pattern', r'[A-Z][a-z]+ \d{1,2}, \d{4}'), clean(card))
            if date_text:
                try:
                    day = datetime.strptime(date_text.group(), source['card_date_format']).date().isoformat()
                except ValueError:
                    pass
        for row in parser.rows:
            row['published_at'] = published
            if published:
                for key in ('source_date', 'date_precision', 'date_basis'):
                    row.pop(key, None)
            elif day:
                row.update(source_date=day, date_precision='day', date_basis='card_text')
        rows.extend(parser.rows)
    return rows


def select_sources(sources, lane):
    return [s for s in sources if s.get('status') != 'disabled' and s.get('monitor_lane', 'routine') == lane]


def merge_candidates(previous, observed, now):
    rows = {row['candidate_id']: dict(row) for row in previous}
    for row in observed:
        old = rows.get(row['candidate_id'], {})
        first = old.get('first_seen_at', now)
        fingerprint = sha256(json.dumps({k: row.get(k) for k in ('title', 'url', 'published_at', 'source_date')},
                                       sort_keys=True).encode()).hexdigest()
        source_time = row.get('published_at')
        delta = (datetime.fromisoformat(first) - datetime.fromisoformat(source_time)).total_seconds() if source_time else None
        rows[row['candidate_id']] = {**row, 'first_seen_at': first, 'last_seen_at': now,
            'fingerprint': fingerprint,
            'content_changed_at': old.get('content_changed_at', now) if old.get('fingerprint') == fingerprint else now,
            'source_to_discovery_seconds': delta if delta is not None and delta >= 0 else None,
            'date_status': 'unknown' if not source_time else ('future' if delta is not None and delta < -600 else 'reported')}
    cutoff = datetime.fromisoformat(now) - timedelta(days=30)
    return sorted((r for r in rows.values() if datetime.fromisoformat(r['last_seen_at']) >= cutoff),
                  key=lambda r: (r['first_seen_at'], r['candidate_id']), reverse=True)


def collect_source(source):
    if source.get('method') == 'manual':
        return {'source_id': source['id'], 'status': 'manual_pending', 'items': []}
    try:
        request = Request(source['url'], headers={'User-Agent': 'GeNeicanSourceMonitor/1.0'})
        with urlopen(request, timeout=20) as response:
            code = response.status
            deadline = time.monotonic() + 25
            chunks, size = [], 0
            while True:
                if time.monotonic() > deadline:
                    raise TimeoutError('Source body exceeded 25-second read budget')
                chunk = response.read1(min(65536, 2_000_001-size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
                if size > 2_000_000:
                    break
            raw = b''.join(chunks)
        if len(raw) > 2_000_000:
            raise ValueError('Source response exceeds size limit')
        if any(marker in raw.lower() for marker in (b'_incapsula_resource', b'cf-chl-', b'captcha-delivery.com')):
            return {'source_id': source['id'], 'status': 'blocked', 'http_status': code,
                    'error': 'HTTP 200 challenge page; no news was collected', 'count': 0, 'items': []}
        rows = parse_index(raw, source) if source['method'] == 'html' else parse_feed(raw, source)
        if len(rows) == 1 and rows[0]['title'].strip().casefold() in {'no feed access', 'feed disabled', 'rss feed is disabled'}:
            return {'source_id': source['id'], 'status': 'blocked', 'http_status': code,
                    'count': 0, 'error': 'RSS contains an access-denial stub, not news', 'items': []}
        rows = list({r['candidate_id']: r for r in rows}.values())[:60]
        cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
        instant = datetime.now(timezone.utc)
        dated = [datetime.fromisoformat(r['published_at']) for r in rows if r['published_at']]
        recent = [d for d in dated if cutoff <= d <= instant + timedelta(minutes=10)]
        days = [r['source_date'] for r in rows if r.get('source_date')]
        recent_days = [d for d in days if cutoff.date().isoformat() <= d <= instant.date().isoformat()]
        status = ('empty' if not rows else 'ok' if recent else 'dated_index' if recent_days else
                  'stale' if dated or days else 'freshness_unknown')
        return {'source_id': source['id'], 'status': status, 'http_status': code,
                'count': len(rows), 'dated_count': len(dated), 'recent_count': len(recent),
                'recent_date_only_count': len(recent_days), 'undated_count': len(rows)-len(dated)-len(days),
                'latest_published_at': max(dated).isoformat() if dated else None,
                'latest_source_date': max(days) if days else None, 'items': rows}
    except Exception as error:
        # Exception type and bounded public URL errors only; never dump request headers.
        return {'source_id': source['id'], 'status': 'error', 'error': type(error).__name__ + ': ' + str(error)[:200], 'items': []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lane', choices=['urgent', 'routine'], required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'monitoring-output')
    parser.add_argument('--previous', type=Path)
    parser.add_argument('--source', action='append', help='Limit an acceptance run to named source IDs')
    parser.add_argument('--force-check', action='store_true', help='Explicit acceptance run bypasses failed-source backoff')
    args = parser.parse_args()
    sources = select_sources(json.loads((ROOT / 'registry/sources.json').read_text(encoding='utf-8')), args.lane)
    if args.source:
        sources = [s for s in sources if s['id'] in args.source]
    if not sources:
        raise SystemExit('No sources selected')
    now = datetime.now(timezone.utc).isoformat(timespec='seconds')
    try:
        from .source_health import should_check
    except ImportError:
        from source_health import should_check
    health_file = ROOT / 'data/source-health.json'
    previous_health = json.loads(health_file.read_text('utf-8')).get('sources', {}) if health_file.exists() else {}
    def attempt(source):
        old = previous_health.get(source['id'], {})
        signature = sha256(json.dumps({k: source.get(k) for k in
            ('url', 'method', 'link_pattern', 'card_tag', 'card_class', 'card_date_format',
             'card_date_pattern', 'url_date_pattern', 'url_date_format', 'exclude_titles')}, sort_keys=True).encode()).hexdigest()
        if not args.force_check and not should_check(old, now, signature=signature):
            return dict(source_id=source['id'], status='backoff', retry_after=old['retry_after'], items=[])
        result = collect_source(source)
        result.update(url=source['url'], method=source['method'], signature=signature)
        return result
    with ThreadPoolExecutor(max_workers=5) as pool:
        health = list(pool.map(attempt, sources))
    observed = [row for result in health for row in result.pop('items')]
    previous = json.loads(args.previous.read_text(encoding='utf-8')) if args.previous and args.previous.exists() else []
    rows = merge_candidates(previous, observed, now)
    report = {'checked_at': now, 'lane': args.lane, 'environment': 'GitHub Actions' if os.environ.get('GITHUB_ACTIONS') == 'true' else 'local', 'health': health, 'observed': len(observed),
              'new_candidates': sum(r['first_seen_at'] == now for r in rows), 'retained_candidates': len(rows),
              'verified': 0, 'published': 0, 'model_calls': 0}
    args.output.mkdir(parents=True, exist_ok=True)
    for name, value in [('candidates.json', rows), ('health.json', report)]:
        (args.output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))
    if not any(r['status'] in {'ok', 'dated_index', 'freshness_unknown', 'backoff'} for r in health):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
