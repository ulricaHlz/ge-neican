"""Resolve evidence citations in reviewed period reports."""

import argparse
from datetime import date
import json
from pathlib import Path


CITATION_FIELDS = ("supporting_event_ids", "counter_event_ids", "background_event_ids")
DAILY_FILES = "????-??-??.json"


def archive_index(data_root):
    index = {}
    for folder in (data_root, data_root / "reserve"):
        for path in sorted(folder.glob(DAILY_FILES), reverse=True):
            for event in json.loads(path.read_text(encoding="utf-8"))["items"]:
                event_id = event.get("event_id")
                if not event_id:
                    continue
                entry = index.setdefault(event_id, {"event": event, "paths": []})
                relative = path.relative_to(data_root).as_posix()
                if relative not in entry["paths"]:
                    entry["paths"].append(relative)
    return index


def validate_period(report, index):
    start = date.fromisoformat(report["from"])
    end = date.fromisoformat(report["to"])
    if start > end:
        raise ValueError("Invalid reporting window")
    errors = []
    for item in report["items"]:
        seen = set()
        for field in CITATION_FIELDS:
            refs = item.get(field, [])
            prefix = item.get("event_id", item.get("title", "<untitled>"))
            if not isinstance(refs, list) or any(not isinstance(ref, str) or not ref for ref in refs):
                errors.append(f"{prefix}: {field} must be a list of event IDs")
                continue
            for ref in refs:
                if ref in seen:
                    errors.append(f"{prefix}: repeated event {ref}")
                    continue
                seen.add(ref)
                if ref not in index:
                    errors.append(f"{prefix}: unknown event {ref}")
                    continue
                if field == "background_event_ids":
                    continue
                event = index[ref]["event"]
                try:
                    event_day = date.fromisoformat((event.get("event_time") or event["time"])[:10])
                except (KeyError, TypeError, ValueError):
                    errors.append(f"{prefix}: {ref} has no usable event date")
                    continue
                if not start <= event_day <= end:
                    errors.append(f"{prefix}: {ref} is outside the period; cite it as background")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    args = parser.parse_args()
    index = archive_index(args.data)
    all_errors = []
    for path in sorted((args.data / "periods").glob("*.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        if report.get("mode") != "reviewed":
            continue
        errors = validate_period(report, index)
        linked = sum(bool(item.get("supporting_event_ids")) for item in report["items"])
        print(f"{path.name}: {linked}/{len(report['items'])} topics have supporting event IDs")
        all_errors.extend(f"{path.name}: {error}" for error in errors)
    if all_errors:
        raise SystemExit("\n".join(all_errors))


if __name__ == "__main__":
    main()
