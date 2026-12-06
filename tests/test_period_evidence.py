import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.period_evidence import archive_index, validate_period


class PeriodEvidenceTests(unittest.TestCase):
    def test_resolves_duplicate_archive_entries_and_checks_period_boundaries(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "reserve").mkdir()
            for path, event_id, day in (
                ("2026-12-05.json", "inside", "2026-12-05"),
                ("reserve/2026-12-05.json", "inside", "2026-12-05"),
                ("reserve/2026-11-26.json", "older", "2026-11-26"),
            ):
                (root / path).write_text(
                    json.dumps({"items": [{"event_id": event_id, "time": day}]}),
                    encoding="utf-8",
                )
            events = archive_index(root)
            self.assertEqual(events["inside"]["paths"], [
                "2026-12-05.json", "reserve/2026-12-05.json",
            ])
            report = {"from": "2026-11-29", "to": "2026-12-05", "items": [{
                "event_id": "topic", "supporting_event_ids": ["inside"],
                "counter_event_ids": ["older", "missing"],
            }]}
            errors = validate_period(report, events)
            self.assertEqual(errors, [
                "topic: older is outside the period; cite it as background",
                "topic: unknown event missing",
            ])
            report["items"][0].update(
                counter_event_ids=[], background_event_ids=["older"],
            )
            self.assertEqual(validate_period(report, events), [])
