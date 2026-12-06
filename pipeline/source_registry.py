"""Validate source metadata without claiming that a feed is reachable."""

import re
from urllib.parse import urlsplit


SOURCE_TYPES = {
    "aggregator",
    "government",
    "international",
    "media",
    "public_media",
    "state_media",
}
COLLECTION_METHODS = {"manual", "rss", "html"}
STATUSES = {"active", "disabled", "pending_validation"}
COUNTRY_CODE = re.compile(r"^(?:[A-Z]{2}|GLOBAL|AFRICA|ASIA)$")
LANGUAGE_TAG = re.compile(r"^[a-z]{2,3}(?:-[A-Z]{2})?$")


def validate_sources(sources):
    """Return stable, human-readable validation errors for a source list."""
    errors = []
    seen_ids = set()
    for source in sources:
        source_id = source.get("id") or "<missing-id>"
        if source_id in seen_ids:
            errors.append(f"duplicate source id: {source_id}")
        seen_ids.add(source_id)

        for field in ("id", "region", "name", "url", "type", "method", "status"):
            if not source.get(field):
                errors.append(f"{source_id}: missing {field}")

        countries = source.get("countries")
        if not isinstance(countries, list) or not countries:
            errors.append(f"{source_id}: countries must be a non-empty list")
        else:
            for country in countries:
                if not isinstance(country, str) or not COUNTRY_CODE.fullmatch(country):
                    errors.append(f"{source_id}: invalid country code {country}")

        languages = source.get("languages")
        if not isinstance(languages, list) or not languages:
            errors.append(f"{source_id}: languages must be a non-empty list")
        else:
            for language in languages:
                if not isinstance(language, str) or not LANGUAGE_TAG.fullmatch(language):
                    errors.append(f"{source_id}: invalid language tag {language}")

        source_type = source.get("type")
        if source_type and source_type not in SOURCE_TYPES:
            errors.append(f"{source_id}: unsupported source type {source_type}")
        method = source.get("method")
        if method and method not in COLLECTION_METHODS:
            errors.append(f"{source_id}: unsupported collection method {method}")
        if method == "html" and not source.get("link_pattern"):
            errors.append(f"{source_id}: HTML monitoring requires a link_pattern")
        status = source.get("status")
        if status and status not in STATUSES:
            errors.append(f"{source_id}: unsupported status {status}")

        parsed = urlsplit(source.get("url", ""))
        if parsed.scheme != "https" or not parsed.netloc:
            errors.append(f"{source_id}: url must be an absolute HTTPS URL")
    return errors
