import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

from audio_queue import mark_failure, merge_episodes, select_work


NOW = dt.datetime(2026, 12, 6, 12, 0, tzinfo=dt.timezone.utc)


class AudioQueueTests(unittest.TestCase):
    def test_cross_platform_duplicates_share_one_audio_item(self):
        shared_audio = "https://cdn.example.com/episode.m4a?token=temporary"
        items = merge_episodes(
            [{"episode_id": "xiao-1", "url": "https://xiao/1", "audio_url": shared_audio}],
            [{"episode_id": "xmly-9", "url": "https://xmly/9", "audio_url": shared_audio}],
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["episode_id"], "xiao-1")
        self.assertEqual(items[0]["alternate_episode_ids"], ["xmly-9"])
        self.assertEqual(items[0]["alternate_urls"], ["https://xmly/9"])

    def test_selects_every_pending_episode_in_24_hours_and_retry_in_72(self):
        items = [
            self.episode("fresh-1", 2, "pending_audio_asr"),
            self.episode("fresh-2", 20, "download_failed", attempts=1),
            self.episode("retry-1", 60, "asr_failed", attempts=2),
            self.episode("too-old", 80, "download_failed", attempts=1),
            self.episode("attempt-cap", 50, "download_failed", attempts=3),
            self.episode("done", 1, "machine_transcript_unreviewed"),
        ]
        selected = select_work(items, NOW)
        self.assertEqual([item["episode_id"] for item in selected], ["fresh-1", "fresh-2", "retry-1"])

    def test_retry_after_is_respected(self):
        waiting = self.episode("waiting", 3, "download_failed", attempts=1)
        waiting["retry_after"] = (NOW + dt.timedelta(minutes=1)).isoformat()
        self.assertEqual(select_work([waiting], NOW), [])

    def test_merge_does_not_downgrade_private_transcript_state(self):
        existing = {
            "episode_id": "episode-1",
            "url": "https://xiao/1",
            "audio_url": "https://cdn.example.com/1.m4a",
            "status": "machine_transcript_unreviewed",
            "transcript_available": True,
            "transcript_storage": "private",
        }
        discovered = dict(existing, status="pending_audio_asr", transcript_available=False)
        merged = merge_episodes([existing], [discovered])[0]
        self.assertEqual(merged["status"], "machine_transcript_unreviewed")
        self.assertTrue(merged["transcript_available"])
        self.assertEqual(merged["transcript_storage"], "private")

    def test_failure_records_retry_metadata_without_credentials(self):
        failed = mark_failure(
            self.episode("failed", 1, "pending_audio_asr"),
            stage="download",
            error="DNS lookup failed",
            now=NOW,
        )
        self.assertEqual(failed["status"], "download_failed")
        self.assertEqual(failed["attempts"], 1)
        self.assertEqual(failed["last_error"], "DNS lookup failed")
        self.assertEqual(failed["retry_after"], (NOW + dt.timedelta(minutes=15)).isoformat())

    @staticmethod
    def episode(episode_id, age_hours, status, attempts=0):
        return {
            "episode_id": episode_id,
            "url": f"https://example.com/{episode_id}",
            "published_at": (NOW - dt.timedelta(hours=age_hours)).isoformat(),
            "status": status,
            "attempts": attempts,
        }


if __name__ == "__main__":
    unittest.main()
