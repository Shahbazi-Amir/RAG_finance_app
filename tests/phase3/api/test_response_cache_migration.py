"""Regression coverage for legacy response cache files and safe key reuse."""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from src.phase3.rag_runtime.arvan_turn_policy import ResponseCache


ANSWER = {
    "outcome": "ANSWER", "issues": [],
    "claims": [{"text": "نمونه", "citation": {"quote": "نمونه", "chunk_id": "sample"}}],
}


class ResponseCacheMigrationTests(unittest.TestCase):
    def test_pinned_legacy_version_and_question_mark_are_reused_without_relabeling(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            cache = ResponseCache(root, 60, "active", clock=lambda: 0, compatible_versions=("accepted",))
            key = cache._legacy_key("نمونه؟", "accepted")
            with sqlite3.connect(cache.path) as db:
                db.execute("INSERT INTO response_cache VALUES (?,?,?,NULL)", (key, 60, json.dumps(ANSWER)))
            self.assertIsNone(cache.read("نمونه", contextual=True))
            self.assertEqual(cache.read("نمونه", contextual=False), ANSWER)
            with sqlite3.connect(cache.path) as db:
                self.assertEqual(db.execute("SELECT version FROM response_cache").fetchone(), ("accepted",))
            unrelated = ResponseCache(root, 60, "other", clock=lambda: 0)
            self.assertIsNone(unrelated.read("نمونه", contextual=False))

    def test_legacy_rows_survive_and_version_is_lazily_attributed(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            cache = ResponseCache(root, 60, "revision", clock=lambda: 0)
            key = cache._legacy_key("نمونه")
            with sqlite3.connect(cache.path) as db:
                db.execute("DROP TABLE response_cache")
                db.execute("CREATE TABLE response_cache(key TEXT PRIMARY KEY, expires REAL, payload TEXT)")
                db.executemany("INSERT INTO response_cache VALUES (?,?,?)", [
                    (key, 60, json.dumps(ANSWER)), ("unattributed", 60, json.dumps(ANSWER)),
                ])
            cache = ResponseCache(root, 60, "revision", clock=lambda: 0)
            ResponseCache(root, 60, "revision", clock=lambda: 0)
            self.assertEqual(cache.read("نمونه", contextual=False), ANSWER)
            with sqlite3.connect(cache.path) as db:
                self.assertEqual(dict(db.execute("SELECT key,version FROM response_cache")), {
                    key: "revision", "unattributed": None,
                })

    def test_persian_keys_preserve_meaningful_internal_boundaries(self):
        with TemporaryDirectory() as folder:
            cache = ResponseCache(Path(folder), 60, "revision")
            cache.save("يك  نمونه؟", ANSWER, contextual=False)
            self.assertEqual(cache.read("یک نمونه!", contextual=False), ANSWER)
            self.assertIsNone(cache.read("یک‌نمونه", contextual=False))
            self.assertIsNone(cache.read("یک، نمونه", contextual=False))
            cache.save("می‌شود؟", ANSWER, contextual=False)
            self.assertEqual(cache.read("می ‌ ‌ شود!", contextual=False), ANSWER)
            cache.save("مقدار ۱!", ANSWER, contextual=False)
            self.assertIsNone(cache.read("مقدار ۱", contextual=False))

    def test_rejected_read_is_evicted_and_a_later_read_misses(self):
        with TemporaryDirectory() as folder:
            cache = ResponseCache(Path(folder), 60, "revision")
            cache.save("نمونه", ANSWER, contextual=False)
            self.assertEqual(cache.lookup("نمونه", contextual=False, validate=lambda _: False),
                             (None, "cache_fallback", "INVALID_CACHED_RESULT"))
            self.assertEqual(cache.lookup("نمونه", contextual=False),
                             (None, "cache_miss", "ABSENT_OR_EXPIRED"))
