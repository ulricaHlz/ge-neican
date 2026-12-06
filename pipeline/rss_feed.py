"""Build RSS 2.0 from the public daily archives."""

from datetime import datetime, timezone
from email.utils import format_datetime
from html import escape
import json
from urllib.parse import quote
import xml.etree.ElementTree as ET
try:
    from .news_history import render_history, news_filename
except ImportError:
    from news_history import render_history, news_filename

BASE = "https://ulricahlz.github.io/ge-neican/"
ATOM = "http://www.w3.org/2005/Atom"
ET.register_namespace("atom", ATOM)


def isolate_feed(content, feed_path):
    """A permanent new subscription identity, independent of retired reader items."""
    root = ET.fromstring(content)
    channel = root.find("channel")
    self_link = channel.find(f"{{{ATOM}}}link")
    if self_link is None:
        self_link = ET.SubElement(channel, f"{{{ATOM}}}link", rel="self", type="application/rss+xml")
    self_link.set("href", BASE + feed_path)
    for item in list(channel.findall("item")):
        if item.findtext("category") == "订阅服务":
            channel.remove(item)
            continue
        guid = item.find("guid")
        if guid is None or not guid.text:
            raise ValueError("Isolated subscriptions require stable item IDs")
        guid.text = "ge-neican:reader-v2:" + guid.text.removeprefix("ge-neican:")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def region_title(event):
    continents = {"亚洲", "欧洲", "美洲", "非洲", "大洋洲"}
    regions = []
    extra = event.get("regions", [])
    extra = extra if isinstance(extra, list) else []
    for region in [event.get("region"), *extra]:
        if region in continents and region not in regions:
            regions.append(region)
    label = "【" + ("·".join(regions) if regions else "地区待核") + "】"
    title = event["title"]
    return title if title.startswith(label) else label + title


def event_date(event):
    values = [event.get("published_at"), event.get("reported_at"), event.get("event_time"), event.get("time")]
    values.extend(update.get("at") or update.get("date") for update in event.get("updates", [])
                  if update.get("kind") in {"substantive_update", "claim_revision"})
    dates = []
    for value in values:
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            dates.append(stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc))
        except (AttributeError, TypeError, ValueError):
            continue
    if not dates:
        raise ValueError("RSS event has no valid publication date")
    return max(dates)


def build_feed(data_root, feed_path="feed.xml"):
    dates = json.loads((data_root / "index.json").read_text(encoding="utf-8"))
    events = {}
    for day in sorted(dates, reverse=True):
        report = json.loads((data_root / f"{day}.json").read_text(encoding="utf-8"))
        for event in report["items"]:
            if event.get("display_level") in {"C", "exclude"}:
                continue
            identity = event.get("event_id")
            if not identity:
                raise ValueError("RSS requires a stable event ID")
            if identity not in events or event_date(event) > event_date(events[identity]):
                events[identity] = event
    notices = data_root / "rss-notices.json"
    if notices.is_file():
        now = datetime.now(timezone.utc)
        for notice in json.loads(notices.read_text(encoding="utf-8")):
            expires = datetime.fromisoformat(notice["expires_at"])
            if event_date(notice) <= now < expires:
                events[notice["event_id"]] = notice
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    for tag, text in {"title": "阁《内部参考》·最新形势", "link": BASE,
                      "description": "国际时事公开新闻与实质更新", "language": "zh-CN"}.items():
        ET.SubElement(channel, tag).text = text
    ET.SubElement(channel, f"{{{ATOM}}}link", href=BASE + feed_path, rel="self",
                  type="application/rss+xml")
    selected = sorted(events.values(), key=lambda item: (event_date(item), item["event_id"]), reverse=True)[:100]
    # A presentation change rebuilds the feed even when no event date changes.
    ET.SubElement(channel, "lastBuildDate").text = format_datetime(datetime.now(timezone.utc), usegmt=True)
    for event in selected:
        item = ET.SubElement(channel, "item")
        identity = quote(event["event_id"], safe="")
        ET.SubElement(item, "title").text = region_title(event)
        ET.SubElement(item, "link").text = BASE if event.get("category") == "订阅服务" else BASE + "news/" + news_filename(event["event_id"])
        ET.SubElement(item, "guid", isPermaLink="false").text = "ge-neican:" + event["event_id"]
        ET.SubElement(item, "pubDate").text = format_datetime(event_date(event).astimezone(timezone.utc), usegmt=True)
        facts = event.get("facts") or ""
        paragraphs = facts if isinstance(facts, list) else [facts]
        body = []
        for paragraph in paragraphs:
            text = paragraph if isinstance(paragraph, str) else paragraph.get("text", "")
            if text:
                body.append("<p>" + escape(text).replace("\n", "<br />") + "</p>")
        body.append(render_history(event))
        sources = []
        for source in event.get("sources", []):
            url = source.get("url", "")
            if url.startswith("https://"):
                name = source.get("name") or "原始来源"
                sources.append(f'<a href="{escape(url, quote=True)}">{escape(name)}</a>')
        if sources:
            body.append("<p>来源：" + " · ".join(sources) + "</p>")
        ET.SubElement(item, "description").text = "".join(body)
        if event.get("category"):
            ET.SubElement(item, "category").text = event["category"]
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
