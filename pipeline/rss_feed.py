"""Build RSS 2.0 from the public daily archives."""

from datetime import datetime, timezone
from email.utils import format_datetime
import json
from urllib.parse import quote
import xml.etree.ElementTree as ET

BASE = "https://ulricahlz.github.io/ge-neican/"
ATOM = "http://www.w3.org/2005/Atom"
ET.register_namespace("atom", ATOM)


def event_date(event):
    values = [event.get("reported_at"), event.get("event_time"), event.get("time")]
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


def build_feed(data_root):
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
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    for tag, text in {"title": "阁《内部参考》", "link": BASE,
                      "description": "国际时事公开新闻与实质更新", "language": "zh-CN"}.items():
        ET.SubElement(channel, tag).text = text
    ET.SubElement(channel, f"{{{ATOM}}}link", href=BASE + "feed.xml", rel="self",
                  type="application/rss+xml")
    selected = sorted(events.values(), key=lambda item: (event_date(item), item["event_id"]), reverse=True)[:100]
    if selected:
        ET.SubElement(channel, "lastBuildDate").text = format_datetime(event_date(selected[0]).astimezone(timezone.utc), usegmt=True)
    for event in selected:
        item = ET.SubElement(channel, "item")
        identity = quote(event["event_id"], safe="")
        ET.SubElement(item, "title").text = event["title"]
        ET.SubElement(item, "link").text = BASE + "#event-" + identity
        ET.SubElement(item, "guid", isPermaLink="false").text = "ge-neican:" + event["event_id"]
        ET.SubElement(item, "pubDate").text = format_datetime(event_date(event).astimezone(timezone.utc), usegmt=True)
        facts = event.get("facts", "")
        if isinstance(facts, list):
            facts = "\n".join(row if isinstance(row, str) else row.get("text", "") for row in facts)
        source_lines = [f"{source.get('name', '来源')} {source['url']}" for source in event.get("sources", []) if source.get("url", "").startswith("https://")]
        ET.SubElement(item, "description").text = str(facts) + "\n\n" + "\n".join(source_lines)
        if event.get("category"):
            ET.SubElement(item, "category").text = event["category"]
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
