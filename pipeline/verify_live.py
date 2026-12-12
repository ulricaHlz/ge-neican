"""Compare the deployed release, public archives and RSS with the staged artifact."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import time
import urllib.request
import xml.etree.ElementTree as ET

BASE = 'https://ulricahlz.github.io/ge-neican/'


def feed_rows(raw):
    return [(item.findtext('guid'), item.findtext('title'), item.findtext('link'),
             item.findtext('description')) for item in ET.fromstring(raw).findall('./channel/item')]


def text_digest(raw):
    # Compare UTF-8 static content across Windows worktrees and Linux artifacts.
    # Only CRLF/LF is normalized; changed text/data must still fail acceptance.
    return sha256(raw.replace(b'\r\n', b'\n')).digest()


def verify(stage, revision, fetch):
    release = json.loads(fetch('release.json'))
    if release.get('commit') != revision:
        raise ValueError('Live release does not match the deployed commit')
    checked = ['release.json']
    public_index = json.loads((stage / 'data/index.json').read_text(encoding='utf-8'))
    periods = [f'data/periods/{days}.json' for days in (7, 30, 365) if (stage / f'data/periods/{days}.json').exists()]
    for path in ['index.html', 'data/index.json', *[f'data/{day}.json' for day in public_index], *periods]:
        if text_digest(fetch(path)) != text_digest((stage / path).read_bytes()):
            raise ValueError('Live public content differs: ' + path)
        checked.append(path)
    for name in ('latest', 'weekly', 'monthly', 'yearly'):
        path = f'feeds/{name}.xml'
        expected = feed_rows((stage / path).read_bytes())
        actual = feed_rows(fetch(path))
        if actual != expected:
            raise ValueError('Live RSS entries differ: ' + path)
        ids = [row[0] for row in actual]
        if len(ids) != len(set(ids)):
            raise ValueError('Duplicate RSS GUID: ' + path)
        checked.append(path)
        if actual:
            link = actual[0][2]
            if not link.startswith(BASE):
                raise ValueError('Unexpected public article URL')
            article = link[len(BASE):]
            if text_digest(fetch(article)) != text_digest((stage / article).read_bytes()):
                raise ValueError('Live article differs: ' + article)
            checked.append(article)
    return dict(status='verified', revision=revision,
                checked_at=datetime.now(timezone.utc).isoformat(timespec='seconds'), paths=checked)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path)
    parser.add_argument('revision')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()

    def fetch(path):
        with urllib.request.urlopen(BASE + path + '?verify=' + args.revision, timeout=20) as response:
            return response.read()

    report = None
    for attempt in range(6):
        try:
            report = verify(args.stage, args.revision, fetch)
            break
        except Exception as error:
            report = dict(status='failed', revision=args.revision, error=str(error))
            if attempt < 5:
                time.sleep(5)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))
    if report['status'] != 'verified':
        raise SystemExit(1)
