"""Persistent calendar editions of public archived news; no generated analysis."""

import argparse
import calendar
from datetime import date, datetime, time, timedelta, timezone
from email.utils import format_datetime
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

try:
    from .rss_feed import BASE, ATOM, event_date, region_title, isolate_feed
    from .feed_content import paragraphs, render_supplements
except ImportError:
    from rss_feed import BASE, ATOM, event_date, region_title, isolate_feed
    from feed_content import paragraphs, render_supplements

LOCAL = timezone(timedelta(hours=8))
KINDS = {'weekly': '周报', 'monthly': '月报', 'yearly': '年报'}


def bounds(kind, day):
    day = date.fromisoformat(day) if isinstance(day, str) else day
    if kind == 'weekly':
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=6)
    if kind == 'monthly':
        return day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])
    if kind == 'yearly':
        return date(day.year, 1, 1), date(day.year, 12, 31)
    raise ValueError('Unknown calendar kind')


def refresh(data_root, now=None):
    """Upsert snapshots, retaining first publication and a content revision journal."""
    now = (now or datetime.now(LOCAL)).astimezone(LOCAL)
    today = now.date()
    target = data_root / 'digests'
    target.mkdir(exist_ok=True)
    events, archive_days = {}, []
    for day in sorted(set(json.loads((data_root / 'index.json').read_text(encoding='utf-8')))):
        if date.fromisoformat(day) > today:
            continue
        archive_days.append(day)
        for event in json.loads((data_root / f'{day}.json').read_text(encoding='utf-8'))['items']:
            if event.get('display_level') in {'C', 'exclude'}:
                continue
            identity = event.get('event_id')
            if not identity:
                raise ValueError('Calendar editions require stable event IDs')
            # Date membership uses the underlying event date, not a later revision date.
            stamp = event_date({'time': event.get('event_time') or event.get('time') or day})
            if stamp > now:
                continue
            if identity not in events or (event_date(event), day) > (event_date(events[identity][0]), events[identity][2]):
                events[identity] = (event, stamp.astimezone(LOCAL).date(), day)
    groups = {}
    for path in target.glob('*.json'):
        previous = json.loads(path.read_text(encoding='utf-8'))
        groups[(previous['kind'], date.fromisoformat(previous['from']), date.fromisoformat(previous['to']))] = []
    for event, day, archive in events.values():
        for kind in KINDS:
            start, end = bounds(kind, day)
            group = groups.setdefault((kind, start, end), [])
            group.append({**event, 'archive_date': archive})
    reports = []
    for (kind, start, end), items in sorted(groups.items()):
        identity = f'{kind}-{start}'
        path = target / f'{identity}.json'
        old = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        closes_at = datetime.combine(end + timedelta(days=1), time(8, 15), tzinfo=LOCAL)
        payload = {'id': identity, 'kind': kind, 'from': str(start), 'to': str(end),
                   'status': 'ongoing' if now < closes_at else 'closed',
                   'archive_days': [d for d in archive_days if str(start) <= d <= str(min(end, today))],
                   'items': sorted(items, key=lambda e: (event_date(e), e['event_id']), reverse=True)}
        fingerprint = sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if old.get('fingerprint') == fingerprint:
            reports.append(old)
            continue
        stamp = now.isoformat(timespec='seconds')
        report = {**payload, 'fingerprint': fingerprint,
                  'first_published_at': old.get('first_published_at', stamp), 'updated_at': stamp,
                  'revision_history': old.get('revision_history', []) + [
                      {'at': stamp, 'events': len(items), 'kind': 'created' if not old else
                       ('closed' if old['status'] == 'ongoing' and payload['status'] == 'closed' else 'updated')} ]}
        if old.get('closure_notice_at'):
            report['closure_notice_at'] = old['closure_notice_at']
        elif old.get('status') == 'ongoing' and payload['status'] == 'closed':
            report['closure_notice_at'] = stamp
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        reports.append(report)
    # Retain earlier editions even if the input index later becomes shorter.
    seen = {r['id'] for r in reports}
    reports.extend(json.loads(p.read_text(encoding='utf-8')) for p in sorted(target.glob('*.json'))
                   if p.stem not in seen)
    return reports


def body(report):
    status = '持续更新中' if report['status'] == 'ongoing' else '本期已结期，后续核验仍可修订'
    result = [f'<p>{report["from"]} 至 {report["to"]} · {status}</p>',
              '<p>已入库公开新闻汇编；未经独立的专题分析审核。缺少归档的日期不代表当天没有新闻。</p>',
              f'<p>首次发布：{report["first_published_at"]}；最近更新：{report["updated_at"]}（北京时间）</p>',
              f'<p>去重事件 {len(report["items"])} 条；已有日报 {len(report["archive_days"])} 天：' +
              escape('、'.join(report['archive_days'])) + '</p>']
    for event in report['items']:
        result.append('<h2>' + escape(event['title']) + '</h2>')
        result.append('<p>' + escape(str(event.get('region') or '地区未分类')) + ' · ' +
                      escape(str(event.get('time', ''))) + '</p>')
        facts = event.get('facts') or []
        for fact in facts if isinstance(facts, list) else [facts]:
            text = fact if isinstance(fact, str) else fact.get('text', '')
            result.append('<p>' + escape(text).replace('\n', '<br>') + '</p>')
        links = [f'<a href="{escape(s["url"], quote=True)}">{escape(s.get("name") or "原始来源")}</a>'
                 for s in event.get('sources', []) if s.get('url', '').startswith('https://')]
        result.append('<p>来源：' + (' · '.join(links) or '未提供可用链接，待补核') + '</p>')
        result.append(f'<p>事件 ID：{escape(event["event_id"])}；<a href="{BASE}data/{event["archive_date"]}.json">归档依据</a></p>')
    result.append('<h2>本期更新记录</h2><ul>')
    labels = {'created': '首次汇编', 'updated': '内容修订', 'closed': '期末汇总'}
    for revision in report['revision_history']:
        result.append(f'<li>{revision["at"]} · {labels[revision["kind"]]} · {revision["events"]} 条事件</li>')
    result.append('</ul>')
    return ''.join(result)


def page(title, content):
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light dark">'
            f'<title>{escape(title)}</title><style>body{{max-width:760px;margin:24px auto;padding:0 22px;'
            'font:17px/1.75 system-ui;overflow-wrap:anywhere}a{color:#1769aa}h1{font-size:1.4em;line-height:1.45}'
            'h2{margin-top:2em}p{margin:12px 0}small{font-size:.82em}'
            '@media(prefers-color-scheme:dark){body{background:#101010;color:#eee}a{color:#6799d8}}</style>'
            f'<a href="{BASE}">返回新闻网站</a><h1>{escape(title)}</h1>{content}</html>')


def title(report):
    return f'{KINDS[report["kind"]]}｜{report["from"]}—{report["to"]}'


def render_report(report):
    return page(title(report), body(report))


def build_digest_feed(reports, kind):
    root = ET.Element('rss', version='2.0')
    channel = ET.SubElement(root, 'channel')
    for tag, text in {'title': '阁《内部参考》·' + KINDS[kind], 'link': BASE + 'subscriptions.html',
                      'description': '按自然期间归档的已入库新闻汇编，同期持续更新；期末单独通知。',
                      'language': 'zh-CN'}.items():
        ET.SubElement(channel, tag).text = text
    ET.SubElement(channel, f'{{{ATOM}}}link', href=BASE + f'feed-{kind}.xml', rel='self', type='application/rss+xml')
    selected = sorted((r for r in reports if r['kind'] == kind), key=lambda r: r['from'], reverse=True)[:24]
    stamps = []
    for report in selected:
        for closed in (False, True) if report.get('closure_notice_at') else (False,):
            stamp = report['closure_notice_at'] if closed else report['first_published_at']
            stamps.extend([stamp, report['updated_at']])
            item = ET.SubElement(channel, 'item')
            ET.SubElement(item, 'title').text = ('【本期汇总】' if closed else '') + title(report)
            ET.SubElement(item, 'link').text = BASE + 'reports/' + report['id'] + '.html'
            ET.SubElement(item, 'guid', isPermaLink='false').text = 'ge-neican:digest:' + report['id'] + (':closed' if closed else '')
            ET.SubElement(item, 'pubDate').text = format_datetime(datetime.fromisoformat(stamp).astimezone(timezone.utc), usegmt=True)
            ET.SubElement(item, 'description').text = body(report)
    if stamps:
        ET.SubElement(channel, 'lastBuildDate').text = format_datetime(datetime.fromisoformat(max(stamps)).astimezone(timezone.utc), usegmt=True)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def build_opml(include_latest=True, fresh=True):
    root = ET.Element('opml', version='2.0')
    ET.SubElement(ET.SubElement(root, 'head'), 'title').text = '阁《内部参考》订阅'
    folder = ET.SubElement(ET.SubElement(root, 'body'), 'outline', text='阁《内部参考》', title='阁《内部参考》')
    feeds = [('最新形势', 'feed.xml')] if include_latest else []
    for name, filename in feeds + [(name, f'feed-{kind}.xml') for kind, name in KINDS.items()]:
        if fresh:
            filename = 'feeds/' + ('latest' if filename == 'feed.xml' else filename[5:-4]) + '.xml'
        ET.SubElement(folder, 'outline', type='rss', text='阁《内部参考》·' + name,
                      title='阁《内部参考》·' + name, xmlUrl=BASE + filename, htmlUrl=BASE)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def topic_filename(kind, identity):
    return f'topic-{kind}-{sha256(identity.encode()).hexdigest()[:20]}.html'


def topic_date(event):
    updates = list(event.get('updates', [])) + [
        {'kind': 'substantive_update', 'at': node.get('date')}
        for node in event.get('timeline', [])]
    return event_date({**event, 'updates': updates})


def source_links(sources):
    return ' · '.join(
        f'<a href="{escape(s["url"], quote=True)}">{escape(s.get("name") or "原始来源")}</a>'
        for s in sources if s.get('url', '').startswith('https://'))


def topic_body(report, event):
    # Paragraphs and small/strong remain readable when RSS readers remove inline CSS.
    paragraph = 'font-size:17px;margin:10px 0;line-height:1.75'
    muted = 'color:#888;font-size:14px;line-height:1.6'
    meta = [str(event[k]) for k in ('region', 'category') if event.get(k)]
    meta.append(report['from'] + ' 至 ' + report['to'])
    result = ['<p style="' + paragraph + '"><small style="' + muted + '">' +
              escape(' ｜ '.join(meta)) + '</small></p>']
    if event.get('current_status'):
        result.append('<p style="' + paragraph + '">当前状态：' + escape(str(event['current_status'])) + '</p>')
    result.append(paragraphs(event.get('facts') or ''))
    if event.get('background'):
        result.append('<h4>背景与此前进展</h4>' + paragraphs(event['background']))
    result.append(render_supplements(event))
    if event.get('timeline'):
        result.append('<div class="timeline" style="border-left:2px solid #888;margin:16px 0 16px 6px;padding-left:18px">')
        for node in sorted(event['timeline'], key=lambda n: n.get('date', '')):
            result.append('<div class="timeline-node" style="position:relative;padding:0 0 20px">')
            result.append('<span aria-hidden="true" style="position:absolute;display:block;left:-24px;top:8px;'
                          'width:10px;height:10px;border-radius:50%;background:#aaa"></span>')
            date_label = ' · '.join(str(node[k]) for k in ('date', 'status') if node.get(k))
            result.append('<p style="margin:0 0 6px"><small style="' + muted + '">' +
                          escape(date_label) + '</small></p>')
            if node.get('title'):
                result.append('<h4 style="font-size:17px;font-weight:650;margin:3px 0;line-height:1.65">' +
                              escape(str(node['title'])) + '</h4>')
            result.append('<p style="' + paragraph + '">' + escape(str(node.get('text', ''))).replace('\n', '<br />') + '</p>')
            links = source_links(node.get('sources', []))
            if links:
                result.append('<p style="margin:10px 0 0"><small style="font-size:12px;line-height:1.7">' + links + '</small></p>')
            result.append('</div>')
        result.append('</div>')
    for key, label in [('analysis_basis', '分析依据'), ('coverage_note', '证据范围')]:
        if event.get(key):
            result.append('<p style="' + paragraph + '"><small style="' + muted + '">' + label + '：' +
                          escape(str(event[key])) + '</small></p>')
    if report.get('coverage'):
        result.append('<p><small style="' + muted + '">' + escape(report['coverage']) + '</small></p>')
    links = source_links(event.get('sources', []))
    if links:
        result.append('<p style="margin-top:18px"><small style="' + muted + '">参考来源：' + links + '</small></p>')
    return ''.join(result)


def build_topic_feed(report, kind):
    if report.get('mode') != 'reviewed':
        raise ValueError('Topic RSS requires a reviewed period report')
    root = ET.Element('rss', version='2.0')
    channel = ET.SubElement(root, 'channel')
    for tag, text in {'title': '阁《内部参考》·' + KINDS[kind], 'link': BASE,
                      'description': '与网站滚动专题同步；每条为一个事件或专题，持续更新进展。',
                      'language': 'zh-CN'}.items():
        ET.SubElement(channel, tag).text = text
    ET.SubElement(channel, f'{{{ATOM}}}link', href=BASE + f'feed-{kind}.xml', rel='self', type='application/rss+xml')
    events = {}
    for event in report['items']:
        if event.get('display_level') in {'C', 'exclude'}:
            continue
        if not event.get('event_id'):
            raise ValueError('Topic RSS requires a stable event ID')
        events[event['event_id']] = event
    selected = sorted(events.values(), key=lambda e: (topic_date(e), e['event_id']), reverse=True)
    for event in selected:
        item = ET.SubElement(channel, 'item')
        ET.SubElement(item, 'title').text = region_title(event)
        ET.SubElement(item, 'link').text = BASE + 'reports/' + topic_filename(kind, event['event_id'])
        ET.SubElement(item, 'guid', isPermaLink='false').text = f'ge-neican:topic:{kind}:' + event['event_id']
        ET.SubElement(item, 'pubDate').text = format_datetime(topic_date(event).astimezone(timezone.utc), usegmt=True)
        ET.SubElement(item, 'description').text = topic_body(report, event)
        if event.get('category'):
            ET.SubElement(item, 'category').text = event['category']
    ET.SubElement(channel, 'lastBuildDate').text = format_datetime(datetime.now(timezone.utc), usegmt=True)
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def stage_subscriptions(data_root, destination, rolling=None):
    reports = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((data_root / 'digests').glob('*.json'))]
    (destination / 'reports').mkdir(exist_ok=True)
    (destination / 'feeds').mkdir(exist_ok=True)
    links = []
    for (kind, name), days in zip(KINDS.items(), (7, 30, 365)):
        report = rolling[days] if rolling is not None else json.loads((data_root / 'periods' / f'{days}.json').read_text(encoding='utf-8'))
        feed = build_topic_feed(report, kind)
        (destination / f'feed-{kind}.xml').write_bytes(feed)
        (destination / 'feeds' / f'{kind}.xml').write_bytes(isolate_feed(feed, f'feeds/{kind}.xml'))
        for event in report['items']:
            if event.get('display_level') not in {'C', 'exclude'}:
                (destination / 'reports' / topic_filename(kind, event['event_id'])).write_text(
                    page(event['title'], topic_body(report, event)), encoding='utf-8')
        aliases_path = data_root / 'period-topic-aliases.json'
        aliases = json.loads(aliases_path.read_text(encoding='utf-8')) if aliases_path.exists() else {}
        for old, canonical in aliases.get(kind, {}).items():
            target = BASE + 'reports/' + topic_filename(kind, canonical)
            redirect = page('专题已合并', '<p>此专题已并入同一议题，<a href="' +
                            escape(target, quote=True) + '">查看持续更新的专题</a>。</p>')
            redirect = redirect.replace('<meta charset="utf-8">',
                '<meta charset="utf-8"><meta http-equiv="refresh" content="0;url=' +
                escape(target, quote=True) + '">', 1)
            (destination / 'reports' / topic_filename(kind, old)).write_text(redirect, encoding='utf-8')
        links.append(f'<li><a href="feed-{kind}.xml">{name}订阅链接</a></li>')
    for report in reports:
        (destination / 'reports' / (report['id'] + '.html')).write_text(render_report(report), encoding='utf-8')
    (destination / 'subscriptions.opml').write_bytes(build_opml())
    (destination / 'subscriptions-reports.opml').write_bytes(build_opml(include_latest=False))
    with ZipFile(destination / 'subscriptions-reports.zip', 'w', compression=ZIP_DEFLATED) as package:
        package.writestr('subscriptions-reports.opml', build_opml(include_latest=False))
    (destination / 'neican-subscriptions.opml').write_bytes(build_opml(fresh=True))
    with ZipFile(destination / 'neican-subscriptions.zip', 'w', compression=ZIP_DEFLATED) as package:
        package.writestr('neican-subscriptions.opml', build_opml(fresh=True))
    archive = ''.join(f'<li><a href="reports/{r["id"]}.html">{title(r)}</a></li>' for r in sorted(reports, key=lambda r: r['from'], reverse=True))
    (destination / 'subscriptions.html').write_text(page('订阅与周月年归档',
        '<p><a href="neican-subscriptions.zip" download="neican-subscriptions.zip" '
        'style="display:inline-block;padding:12px 18px;background:#1769aa;color:white;border-radius:8px">'
        '旧条目仍出现？下载独立的新四订阅包</a></p>'
        '<p>如果删除订阅再添加后仍出现测试消息或旧整期汇编，可用此包迁移到独立的新订阅。'
        '下载 ZIP 后在“文件”中解压，删除旧四订阅，再导入 neican-subscriptions.opml。'
        '新地址以后保持固定；迁移后需重新开启各订阅通知。收藏和阅读状态请先自行保留。</p>'
        '<p><a href="subscriptions-reports.opml" download="subscriptions-reports.opml" '
        'style="display:inline-block;padding:12px 18px;background:#1769aa;color:white;border-radius:8px">'
        '下载周报、月报、年报导入文件</a></p>'
        '<p><a href="subscriptions-reports.zip" download="subscriptions-reports.zip">'
        'iPhone 备用下载：ZIP 压缩包</a></p>'
        '<p>请在 Safari 中点击下载按钮，无需长按或在分享菜单中寻找保存。'
        '如果 OPML 仍显示为文字，改点 ZIP 下载；下载后打开“文件”→“下载项”，点 ZIP 解压，'
        '再到 NetNewsWire → 齿轮 → Import Subscriptions，选择解压出来的 subscriptions-reports.opml。</p>'
        '<p><a href="subscriptions.opml" download="subscriptions.opml">首次使用：下载全部四订阅 OPML 清单</a></p>'
        '<p>在 NetNewsWire 中用 OPML 导入功能选择此文件；也可点下方链接，复制地址后在 Feeds 右下角“＋”逐个添加。'
        '已有最新形势订阅时，只需添加周报、月报、年报三个地址，避免与 feed-mobile.xml 重复订阅。'
        '长按订阅 → Get Info → Notify About New Articles 可开启通知。</p>'
        '<ul><li><a href="feed.xml">最新形势订阅链接</a></li>' + ''.join(links) + '</ul>'
        '<p>周报、月报、年报与网站的七天、三十天、一年滚动专题同步。每条是一个事件或专题，'
        '点开可查看事实、时间线、当前状态和原始来源，不再把整期汇编作为订阅条目。'
        '同一专题保持固定身份持续更新，新专题在阅读器获取后可触发提醒；旧专题修改是否提醒取决于阅读器。'
        '程序每四小时检查；内容仍需来源核验，不会自动编造新的专题判断。</p>'
        '<p>旧的测试通知或整期汇编可能仍保留在阅读器本地。阅读后消失时，可点右上角筛选按钮关闭隐藏已读。</p>'
        '<h2>早期已生成的新闻汇编存档（不再作为 RSS 条目）</h2><ul>' + archive + '</ul>'), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path(__file__).resolve().parents[1] / 'data')
    args = parser.parse_args()
    print(f'Refreshed {len(refresh(args.data))} calendar editions')
