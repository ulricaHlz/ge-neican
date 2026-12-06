"""Measure archive quality without treating a daily file as a rolling feed."""

import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from urllib.parse import urlsplit


def read_items(path):
    return json.loads(path.read_text(encoding="utf-8"))["items"] if path.is_file() else []


def has_source(event):
    for source in event.get("sources") or []:
        if isinstance(source, dict):
            address = urlsplit(source.get("url") or "")
            if address.scheme in {"https", "http"} and address.hostname:
                return True
    return False


def summarize_audio(audio, measured_at):
    if audio is None:
        return None
    episodes = {}
    for episode in audio.get("items", []):
        if episode.get("episode_id"):
            episodes.setdefault(episode["episode_id"], episode)
    rows = list(episodes.values())
    complete = audio.get("coverage", {}).get("complete_feed_verified") is True
    transcribed = {"machine_transcript_unreviewed", "reviewed"}

    def counts(items):
        done = sum(item.get("status") in transcribed for item in items)
        return {
            "discovered_count": len(items),
            "confirmed_download_count": sum(
                (item.get("acceptance_run") or {}).get("download") == "completed"
                for item in items
            ),
            "machine_transcribed_count": done,
            "reviewed_count": sum(item.get("status") == "reviewed" for item in items),
            "transcript_coverage": round(done / len(items), 4) if complete and items else None,
        }

    summary = {**counts(rows), "complete_feed_verified": complete}
    if measured_at:
        dated = []
        for row in rows:
            try:
                published = datetime.fromisoformat(row["published_at"])
                if published.tzinfo and published <= measured_at:
                    dated.append((published, row))
            except (KeyError, TypeError, ValueError):
                continue
        summary["missing_or_invalid_publication_time_count"] = len(rows) - len(dated)
        for hours in (24, 72):
            cutoff = measured_at - timedelta(hours=hours)
            window = counts([row for published, row in dated if cutoff <= published])
            if len(dated) != len(rows):
                window["transcript_coverage"] = None
            summary[f"last_{hours}h"] = window
    return summary


def summarize(public, reserve, audio=None, measured_at=None):
    combined = [*public, *reserve]
    by_id = {}
    id_counts = Counter(row["event_id"] for row in combined if row.get("event_id"))
    for row in combined:
        if row.get("event_id"):
            by_id.setdefault(row["event_id"], row)
    unique = list(by_id.values())
    public_regions = {row["event_id"]: row.get("region") or "未知" for row in public if row.get("event_id")}
    reserve_regions = {row["event_id"]: row.get("region") or "未知" for row in reserve if row.get("event_id")}
    return {
        "public_count": len(public_regions),
        "reserve_count": len(reserve_regions),
        "unique_total": len(unique),
        "duplicate_event_id_count": sum(n > 1 for n in id_counts.values()),
        "missing_event_id_count": len(combined) - sum(id_counts.values()),
        "missing_source_count": sum(not has_source(row) for row in unique),
        "public_regions": dict(Counter(public_regions.values())),
        "reserve_regions": dict(Counter(reserve_regions.values())),
        "categories": dict(Counter(row.get("category") or "未知" for row in unique)),
        "primary_source_counts": dict(Counter(row.get("source_type") or "尚待分类" for row in unique)),
        "audio": summarize_audio(audio, measured_at),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument("--audio", type=Path)
    args = parser.parse_args()
    root = args.data
    day = args.date.isoformat() if args.date else max(
        json.loads((root / "index.json").read_text(encoding="utf-8"))
    )
    measured_at = datetime.now(timezone.utc)
    audio_path = args.audio or max((root / "audio").glob("????-??-??.json"), default=None)
    audio = json.loads(audio_path.read_text(encoding="utf-8")) if audio_path else None
    report = summarize(
        read_items(root / f"{day}.json"), read_items(root / "reserve" / f"{day}.json"),
        audio, measured_at,
    )
    print(json.dumps({
        "date": day, "measured_at": measured_at.isoformat(),
        "basis": "Archive-file date and stable event ID; may include historical backfills",
        "audio_ledger": audio_path.name if audio_path else None,
        **report,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
