"""Recompose rolling topics from public archives and explicit editorial memberships only."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
try:
    from .rss_feed import event_date
except ImportError:
    from rss_feed import event_date

LOCAL = timezone(timedelta(hours=8))
DAYS = (7, 30, 365)

def load(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default

def canonical(identity, aliases):
    seen = set()
    while identity in aliases:
        if identity in seen:
            raise ValueError('Cyclic event alias')
        seen.add(identity)
        identity = aliases[identity]
    return identity

def refs(item):
    result = [item['event_id']]
    for key in ('evidence_event_ids', 'supporting_event_ids', 'background_event_ids', 'related_events'):
        result.extend(x for x in item.get(key, []) if isinstance(x, str))
    return list(dict.fromkeys(result))

def paragraphs(value):
    return [x if isinstance(x, str) else x.get('text', '') for x in
            (value if isinstance(value, list) else [value]) if x]

def build_reports(data, now=None):
    today = (now or datetime.now(LOCAL)).astimezone(LOCAL).date()
    aliases = load(data/'event-aliases.json', {})
    events = {}
    for day in sorted(load(data/'index.json', [])):
        if day > str(today):
            continue
        for row in load(data/(day+'.json'), {'items': []})['items']:
            if row.get('display_level') in {'C', 'exclude'}:
                continue
            identity = canonical(row['event_id'], aliases)
            row = {**row, 'event_id': identity}
            if event_date(row).astimezone(LOCAL).date() > today:
                continue
            if identity not in events or event_date(row) >= event_date(events[identity]):
                events[identity] = row
    output = {}
    for days in DAYS:
        start = today-timedelta(days=days-1)
        active = {k: v for k, v in events.items()
                  if start <= event_date(v).astimezone(LOCAL).date() <= today}
        seed = load(data/'period-seeds'/f'{days}.json', {'items': []})
        claimed, items = set(), []
        for template in seed['items']:
            members = [canonical(k, aliases) for k in refs(template)]
            members = list(dict.fromkeys(k for k in members if k in events))
            selected = [events[k] for k in members if k in active and k not in claimed]
            if not selected:
                # Standalone, previously reviewed thematic analysis with no archive link.
                if not members and start <= event_date(template).astimezone(LOCAL).date() <= today:
                    items.append(deepcopy(template))
                continue
            selected.sort(key=lambda n: (event_date(n), n['event_id']))
            latest = selected[-1]
            topic = deepcopy(template)
            topic['current_status'] = latest.get('current_status') or latest['title']
            topic['time'] = latest['time']
            topic['updates'] = latest.get('updates', [])
            topic['published_at'] = latest.get('published_at', latest['time'])
            # Prior commentary stays explicitly historical, not silently rewritten as new analysis.
            topic['background'] = list(dict.fromkeys(paragraphs(template.get('background', [])) +
                                                     paragraphs(template.get('facts', []))))
            topic['facts'] = paragraphs(latest.get('facts', []))
            topic['facts_is_editorial_note'] = False
            topic['supporting_event_ids'] = [n['event_id'] for n in selected if start.isoformat() <= str(n.get('event_time') or n['time'])[:10] <= today.isoformat()]
            topic['background_event_ids'] = [k for k in members if k not in topic['supporting_event_ids']]
            topic['counter_event_ids'] = [k for k in template.get('counter_event_ids', []) if k in events and k not in topic['supporting_event_ids'] and k not in topic['background_event_ids']]
            for key in ('metrics', 'charts', 'visuals'):
                if key in latest:
                    topic[key] = deepcopy(latest[key])
                else:
                    topic.pop(key, None)
            topic['coverage_note'] = '进展取自已核验公开事件；既有专题说明作为背景保留，非本轮重新核验或新写的分析。'
            nodes = {}
            for node in template.get('timeline', []):
                nodes[(node.get('date'), node.get('title'))] = deepcopy(node)
            for member in [events[k] for k in members]:
                for node in member.get('timeline', []) + member.get('history', []):
                    nodes[(node.get('date'), node.get('title'))] = deepcopy(node)
            for member in selected:
                node = dict(date=event_date(member).astimezone(LOCAL).date().isoformat(),
                            title=member['title'], text='\n'.join(paragraphs(member.get('facts', []))),
                            sources=member.get('sources', []), status='已入库报道')
                # A single member uses its full existing timeline without repeating its body.
                if len(selected) > 1:
                    nodes[(node['date'], node['title'])] = node
            topic['timeline'] = sorted(nodes.values(), key=lambda n: (n.get('date', ''), n.get('title', '')))
            sources = {s['url']: s for s in template.get('sources', []) if s.get('url')}
            for member in selected:
                sources.update({s['url']: s for s in member.get('sources', []) if s.get('url')})
            topic['sources'] = list(sources.values())
            for key in ('countries', 'regions', 'theaters'):
                topic[key] = list(dict.fromkeys(x for m in [template, *selected] for x in m.get(key, [])))
            items.append(topic)
            claimed.update(n['event_id'] for n in selected)
        # Unassigned events keep their original identity and exact reviewed content.
        items.extend(deepcopy(v) for k, v in active.items() if k not in claimed)
        items.sort(key=lambda n: (event_date(n), n['event_id']), reverse=True)
        output[days] = dict(mode='reviewed', from_date=str(start), to=str(today), items=items)
        output[days]['from'] = output[days].pop('from_date')
        output[days].update(coverage='已核验公开事件自动归并；按原事件及明确专题关联更新，未核验线索不进入。历史背景可早于本期，未覆盖日期不代表无新闻。',
                            generated_from='public_archives_and_explicit_topic_memberships',
                            public_event_count=len(active), topic_count=len(items))
    return output

def refresh(data, now=None):
    reports = build_reports(data, now)
    (data/'periods').mkdir(exist_ok=True)
    for days, report in reports.items():
        (data/'periods'/f'{days}.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return reports

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path(__file__).resolve().parents[1]/'data')
    args = parser.parse_args()
    print(json.dumps({k: len(v['items']) for k, v in refresh(args.data).items()}))
