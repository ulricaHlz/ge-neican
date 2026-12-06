import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

from source_registry import validate_sources


class SourceRegistryTests(unittest.TestCase):
    def test_repository_registry_is_valid(self):
        sources = json.loads((ROOT / "registry" / "sources.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_sources(sources), [])

    def test_rejects_duplicate_ids_and_missing_country_language(self):
        source = {
            "id": "EXAMPLE",
            "region": "亚洲",
            "name": "Example",
            "url": "https://example.com/feed.xml",
            "type": "media",
            "method": "rss",
            "status": "pending_validation",
            "countries": [],
            "languages": [],
        }
        errors = validate_sources([source, dict(source)])
        self.assertIn("EXAMPLE: countries must be a non-empty list", errors)
        self.assertIn("EXAMPLE: languages must be a non-empty list", errors)
        self.assertIn("duplicate source id: EXAMPLE", errors)

    def test_rejects_invalid_codes_types_and_methods(self):
        source = {
            "id": "EXAMPLE",
            "region": "亚洲",
            "name": "Example",
            "url": "https://example.com/feed.xml",
            "type": "blog",
            "method": "scrape",
            "status": "verified",
            "countries": ["china"],
            "languages": ["Chinese"],
        }
        errors = validate_sources([source])
        self.assertIn("EXAMPLE: unsupported source type blog", errors)
        self.assertIn("EXAMPLE: unsupported collection method scrape", errors)
        self.assertIn("EXAMPLE: unsupported status verified", errors)
        self.assertIn("EXAMPLE: invalid country code china", errors)
        self.assertIn("EXAMPLE: invalid language tag Chinese", errors)


if __name__ == "__main__":
    unittest.main()
