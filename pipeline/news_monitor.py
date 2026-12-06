"""Low-cost source discovery. No model calls, factual verification or publication."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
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
    return {'candidate_id': sha256(url.encode()).hexdigest(), 'url': url, 'title': clean(title),
            'source_id': source['id'], 'source_name': source.get('name', source['id']),
            'channel_region': source['region'], 'published_at': stamp(published),
            'verification': 'pending'}


def parse_feed(raw, source):
    root = ET.fromstring(raw)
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

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.href = dict(attrs).get('href')
            self.text = []

    def handle_data(self, data):
        if self.href:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag != 'a' or not self.href:
            return
        url = urljoin(self.source['url'], self.href)
        title = clean(' '.join(self.text))
        if (urlsplit(url).hostname == urlsplit(self.source['url']).hostname and
                re.search(self.source['link_pattern'], url) and
                title.lower() not in {t.lower() for t in self.source.get('exclude_titles', [])}):
            row = candidate(self.source, title, url)
            if row:
                self.rows.append(row)
        self.href = None


def parse_index(raw, source):
    parser = IndexParser(source)
    parser.feed(raw.decode('utf-8', errors='replace'))
    return parser.rows


def select_sources(sources, lane):
    return [s for s in sources if s.get('status') != 'disabled' and s.get('monitor_lane', 'routine') == lane]


def merge_candidates(previous, observed, now):
    rows = {row['candidate_id']: dict(row) for row in previous}
    for row in observed:
        old = rows.get(row['candidate_id'], {})
        first = old.get('first_seen_at', now)
        fingerprint = sha256(json.dumps({k: row.get(k) for k in ('title', 'url', 'published_at')},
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
            raw = response.read(2_000_001)
            code = response.status
        if len(raw) > 2_000_000:
            raise ValueError('Source response exceeds size limit')
        rows = parse_index(raw, source) if source['method'] == 'html' else parse_feed(raw, source)
        rows = list({r['candidate_id']: r for r in rows}.values())[:60]
        cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
        dated = [datetime.fromisoformat(r['published_at']) for r in rows if r['published_at']]
        status = 'ok' if rows else 'empty'
        if dated and max(dated) < cutoff:
            status = 'stale'
        return {'source_id': source['id'], 'status': status, 'http_status': code,
                'count': len(rows), 'items': rows}
    except Exception as error:
        # Exception type and bounded public URL errors only; never dump request headers.
        return {'source_id': source['id'], 'status': 'error', 'error': type(error).__name__ + ': ' + str(error)[:200], 'items': []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lane', choices=['urgent', 'routine'], required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'monitoring-output')
    parser.add_argument('--previous', type=Path)
    parser.add_argument('--source', action='append', help='Limit an acceptance run to named source IDs')
    args = parser.parse_args()
    sources = select_sources(json.loads((ROOT / 'registry/sources.json').read_text(encoding='utf-8')), args.lane)
    if args.source:
        sources = [s for s in sources if s['id'] in args.source]
    if not sources:
        raise SystemExit('No sources selected')
    now = datetime.now(timezone.utc).isoformat(timespec='seconds')
    with ThreadPoolExecutor(max_workers=5) as pool:
        health = list(pool.map(collect_source, sources))
    observed = [row for result in health for row in result.pop('items')]
    previous = json.loads(args.previous.read_text(encoding='utf-8')) if args.previous and args.previous.exists() else []
    rows = merge_candidates(previous, observed, now)
    report = {'checked_at': now, 'lane': args.lane, 'health': health, 'observed': len(observed),
              'new_candidates': sum(r['first_seen_at'] == now for r in rows), 'retained_candidates': len(rows),
              'verified': 0, 'published': 0, 'model_calls': 0}
    args.output.mkdir(parents=True, exist_ok=True)
    for name, value in [('candidates.json', rows), ('health.json', report)]:
        (args.output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))
    if not any(r['status'] == 'ok' for r in health):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
