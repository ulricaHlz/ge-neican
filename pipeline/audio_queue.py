"""Deterministic audio discovery ledger and retry selection.

This module does not download audio or run ASR. It makes discovery and failure
state repeatable so a scheduler can safely decide what to attempt next.
"""

import datetime as dt
from copy import deepcopy
from urllib.parse import urlsplit, urlunsplit


PENDING_STATUSES = {"pending_audio_asr", "download_failed", "asr_failed"}
COMPLETED_STATUSES = {"machine_transcript_unreviewed", "reviewed"}


def _parse_time(value):
    if not value:
        return None
    if len(value) == 10:
        return dt.datetime.fromisoformat(value).replace(tzinfo=dt.timezone.utc)
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _audio_identity(item):
    audio_url = item.get("audio_url")
    if audio_url:
        parsed = urlsplit(audio_url)
        return "audio:" + urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, "", ""))
    if item.get("episode_id"):
        return "episode:" + item["episode_id"]
    return "url:" + item.get("url", "")


def merge_episodes(existing, discovered):
    """Merge discoveries without downgrading completed transcript state."""
    merged = []
    positions = {}
    for incoming in [*existing, *discovered]:
        key = _audio_identity(incoming)
        if key not in positions:
            positions[key] = len(merged)
            merged.append(deepcopy(incoming))
            continue

        current = merged[positions[key]]
        original_status = current.get("status")
        original_transcript = current.get("transcript_available")
        original_storage = current.get("transcript_storage")
        for field, value in incoming.items():
            if value is not None and field not in {"episode_id", "url"}:
                current[field] = deepcopy(value)

        alternate_id = incoming.get("episode_id")
        if alternate_id and alternate_id != current.get("episode_id"):
            alternatives = current.setdefault("alternate_episode_ids", [])
            if alternate_id not in alternatives:
                alternatives.append(alternate_id)
        alternate_url = incoming.get("url")
        if alternate_url and alternate_url != current.get("url"):
            alternatives = current.setdefault("alternate_urls", [])
            if alternate_url not in alternatives:
                alternatives.append(alternate_url)

        if original_status in COMPLETED_STATUSES:
            current["status"] = original_status
            current["transcript_available"] = original_transcript
            if original_storage:
                current["transcript_storage"] = original_storage
    return merged


def select_work(items, now, fresh_hours=24, retry_hours=72, max_attempts=3):
    """Select new and retryable episodes in publication order."""
    if now.tzinfo is None:
        raise ValueError("now must include a timezone")
    now_utc = now.astimezone(dt.timezone.utc)
    selected = []
    for item in items:
        if item.get("status") not in PENDING_STATUSES:
            continue
        if item.get("attempts", 0) >= max_attempts:
            continue
        published = _parse_time(item.get("published_at") or item.get("date"))
        if published is None:
            continue
        age = now_utc - published
        window = fresh_hours if age <= dt.timedelta(hours=fresh_hours) else retry_hours
        if age < dt.timedelta(0) or age > dt.timedelta(hours=window):
            continue
        retry_after = _parse_time(item.get("retry_after"))
        if retry_after and retry_after > now_utc:
            continue
        selected.append(item)
    return sorted(selected, key=lambda item: _parse_time(item.get("published_at") or item.get("date")), reverse=True)


def mark_failure(item, stage, error, now):
    """Return a failed ledger item with bounded exponential retry metadata."""
    if stage not in {"download", "asr"}:
        raise ValueError("stage must be download or asr")
    if now.tzinfo is None:
        raise ValueError("now must include a timezone")
    failed = deepcopy(item)
    attempts = failed.get("attempts", 0) + 1
    delay_minutes = min(15 * (2 ** (attempts - 1)), 240)
    failed.update(
        {
            "status": f"{stage}_failed",
            "attempts": attempts,
            "last_error": str(error),
            "last_attempt_at": now.isoformat(),
            "retry_after": (now + dt.timedelta(minutes=delay_minutes)).isoformat(),
        }
    )
    return failed
