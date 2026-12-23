"""Stage the files used by the public news site."""

import argparse
import json
import re
import shutil
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path
from rss_feed import build_feed, isolate_feed
from digest_feed import stage_subscriptions, page
from news_history import news_filename
from rolling_periods import build_reports


def alias_page(canonical):
    target = 'https://ulricahlz.github.io/ge-neican/news/' + news_filename(canonical)
    body = '<p>此重复条目已合并，<a href="' + escape(target, quote=True) + '">查看同一事件的现有记录</a>。</p>'
    return page('事件已合并', body).replace('<meta charset="utf-8">',
        '<meta charset="utf-8"><meta http-equiv="refresh" content="0;url=' + escape(target, quote=True) + '">', 1)


def stage(root: Path, destination: Path, revision: str) -> int:
    index = Path("data/index.json")
    days = json.loads((root / index).read_text(encoding="utf-8"))
    if not isinstance(days, list) or not days or any(
        not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)
        for day in days
    ):
        raise ValueError("News index must contain a nonempty list of dates")
    reports = [Path(f"data/{day}.json") for day in dict.fromkeys(days)]
    rolling = build_reports(root / "data")
    for report in reports:
        payload = json.loads((root / report).read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise ValueError(f"{report} must contain an items array")

    for relative in [Path("index.html"), index, *reports]:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / relative, target)
    (destination / "data/periods").mkdir(parents=True, exist_ok=True)
    for days, report in rolling.items():
        (destination / f"data/periods/{days}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Separate public reading feed. No dependency on the news archive.
    for filename in ("feed.xml", "index.html"):
        source = root / "zhinang" / filename
        if source.is_file():
            (destination / "zhinang").mkdir(exist_ok=True)
            shutil.copyfile(source, destination / "zhinang" / filename)
    feed = build_feed(root / "data")
    (destination / "feed.xml").write_bytes(feed)
    (destination / "feed-mobile.xml").write_bytes(build_feed(root / "data", "feed-mobile.xml"))
    stage_subscriptions(root / "data", destination, rolling)
    (destination / "news").mkdir(exist_ok=True)
    for item in ET.fromstring(feed).findall('channel/item'):
        filename = item.findtext('link', '').rsplit('/', 1)[-1]
        if re.fullmatch(r'[a-f0-9]{20}\.html', filename):
            (destination / 'news' / filename).write_text(
                page(item.findtext('title'), item.findtext('description', '')), encoding='utf-8')
    (destination / "feeds/latest.xml").write_bytes(isolate_feed(build_feed(root / "data"), "feeds/latest.xml"))
    alias_file = root / 'data/event-aliases.json'
    if alias_file.exists():
        for old, canonical in json.loads(alias_file.read_text(encoding='utf-8')).items():
            (destination / 'news' / news_filename(old)).write_text(alias_page(canonical), encoding='utf-8')
    homepage = destination / "index.html"
    html = homepage.read_text(encoding="utf-8")
    html = html.replace('<title>', '<link rel="alternate" type="application/rss+xml" title="阁《内部参考》RSS" href="feed.xml"><title>', 1)
    html = html.replace('<footer>', '<p><a href="subscriptions.html">最新形势 · 周报 · 月报 · 年报订阅与归档</a></p><footer>', 1)
    html = html.replace("a.append(make('h3',String(++j)", "a.id='event-'+encodeURIComponent(n.event_id||n.title);a.append(make('h3',String(++j)", 1)
    html = html.replace("const ds=dates.slice(0,feedLimit);", "const ds=location.hash.startsWith('#event-')?dates:dates.slice(0,feedLimit);", 1)
    html = html.replace("start()</script>", "start();new MutationObserver(()=>{const target=document.getElementById(location.hash.slice(1));if(target)target.scrollIntoView()}).observe(el('news'),{childList:true})</script>", 1)
    # Latest-news history follows the facts; period-topic ordering stays unchanged.
    changes = [
        ("let a=make('article','');", "let deferredHistory=null;let a=make('article','');"),
        ("if(n.timeline?.length){", "const timeline=n.history??n.timeline;if(timeline?.length){"),
        ("tl.className='timeline';for(const step of n.timeline)", "tl.className=activePeriod==='today'?'timeline news-history':'timeline';for(const step of timeline)"),
        ("a.append(tl)}if(Array.isArray(n.metrics)", "if(activePeriod==='today')deferredHistory=tl;else a.append(tl)}if(Array.isArray(n.metrics)"),
        ("for(const v of n.visuals||[])", "if(deferredHistory){a.append(make('h4','历史事件时间线'),deferredHistory)}for(const v of n.visuals||[])"),
    ]
    for before, after in changes:
        if html.count(before) != 1:
            raise ValueError('Homepage history rendering changed; review the staging adapter')
        html = html.replace(before, after, 1)
    html = html.replace('</style>', '.news-history{border-left-style:dashed;border-left-width:1px}</style>', 1)
    homepage.write_text(html, encoding="utf-8")
    (destination / "release.json").write_text(
        json.dumps({"commit": revision}) + "\n", encoding="utf-8"
    )
    return len(reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("revision")
    args = parser.parse_args()
    count = stage(Path(__file__).resolve().parents[1], args.destination, args.revision)
    print(f"Staged {count} indexed reports and the three period views")
