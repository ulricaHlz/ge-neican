"""Stage the files used by the public news site."""

import argparse
import json
import re
import shutil
from pathlib import Path
from rss_feed import build_feed, isolate_feed
from digest_feed import stage_subscriptions


def stage(root: Path, destination: Path, revision: str) -> int:
    index = Path("data/index.json")
    days = json.loads((root / index).read_text(encoding="utf-8"))
    if not isinstance(days, list) or not days or any(
        not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)
        for day in days
    ):
        raise ValueError("News index must contain a nonempty list of dates")
    reports = [Path(f"data/{day}.json") for day in dict.fromkeys(days)]
    periods = [Path(f"data/periods/{days}.json") for days in (7, 30, 365)]
    for report in [*reports, *periods]:
        payload = json.loads((root / report).read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise ValueError(f"{report} must contain an items array")

    for relative in [Path("index.html"), index, *reports, *periods]:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / relative, target)
    (destination / "feed.xml").write_bytes(build_feed(root / "data"))
    (destination / "feed-mobile.xml").write_bytes(build_feed(root / "data", "feed-mobile.xml"))
    stage_subscriptions(root / "data", destination)
    (destination / "feeds/latest.xml").write_bytes(isolate_feed(build_feed(root / "data"), "feeds/latest.xml"))
    homepage = destination / "index.html"
    html = homepage.read_text(encoding="utf-8")
    html = html.replace('<title>', '<link rel="alternate" type="application/rss+xml" title="阁《内部参考》RSS" href="feed.xml"><title>', 1)
    html = html.replace('<footer>', '<p><a href="subscriptions.html">最新形势 · 周报 · 月报 · 年报订阅与归档</a></p><footer>', 1)
    html = html.replace("a.append(make('h3',String(++j)", "a.id='event-'+encodeURIComponent(n.event_id||n.title);a.append(make('h3',String(++j)", 1)
    html = html.replace("const ds=dates.slice(0,feedLimit);", "const ds=location.hash.startsWith('#event-')?dates:dates.slice(0,feedLimit);", 1)
    html = html.replace("start()</script>", "start();new MutationObserver(()=>{const target=document.getElementById(location.hash.slice(1));if(target)target.scrollIntoView()}).observe(el('news'),{childList:true})</script>", 1)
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
