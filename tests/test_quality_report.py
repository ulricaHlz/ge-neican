import unittest

from pipeline.quality_report import summarize


class QualityReportTests(unittest.TestCase):
    def test_deduplicates_layers_and_does_not_infer_audio_coverage(self):
        public = [{"event_id": "duplicate", "region": "亚洲", "category": "政治",
                   "sources": [{"url": "https://example.org/report"}]}]
        reserve = [{"event_id": "duplicate"}, {"event_id": "distinct"}]
        audio = {"coverage": {"complete_feed_verified": False}, "items": [
            {"episode_id": "done", "status": "machine_transcript_unreviewed",
             "acceptance_run": {"download": "completed"}},
            {"episode_id": "waiting", "status": "pending_audio_asr"},
        ]}
        report = summarize(public, reserve, audio)
        self.assertEqual(report["unique_total"], 2)
        self.assertEqual(report["duplicate_event_id_count"], 1)
        self.assertEqual(report["missing_source_count"], 1)
        self.assertEqual(report["primary_source_counts"], {"尚待分类": 2})
        self.assertEqual(report["audio"]["machine_transcribed_count"], 1)
        self.assertEqual(report["audio"]["confirmed_download_count"], 1)
        self.assertIsNone(report["audio"]["transcript_coverage"])
