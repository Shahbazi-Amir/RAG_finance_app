"""Production overlay lifecycle, with a tiny offline retrieval fixture."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, redirect_stderr
import gc
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
import weakref

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "infra/nb23-v4"))
try:
    from worker_startup_state import SnapshotCache, initialize_retrieval, prepare_engine, spec03e_top10
finally:
    sys.path.pop(0)


FIXTURE_ENGINE = '''
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import time

def sha(data):
    return hashlib.sha256(data).hexdigest()

def rows(path):
    return iter(json.loads(path.read_bytes()))

def need(accepted, message):
    if not accepted:
        raise ValueError(message)

def stage(_):
    pass

def retrieve_context(root, outputs, question):
    started = time.monotonic()
    question_sha = sha(question.encode("utf-8"))
    docs_path, postings_path = outputs / "docs.json", outputs / "postings.json"
    manifest_sha = "fixture-manifest"
    dense_sha = sha(b"canonical fixture snapshot")
    collection = "fixture"
    embedding_id = embedding_revision = "fixture"
    chunks = cfg = analyzer = stopwords = np = reranker = None
    stage("ساخت بردار E5 برای سؤال تازه")
    vector = int(question_sha[:2], 16)
    dense_path = root / "qdrant"
    with tempfile.TemporaryDirectory(prefix="nb23-c013-", dir=root.parent) as directory:
        copy_path = Path(directory) / "qdrant"
        shutil.copytree(dense_path, copy_path, ignore=shutil.ignore_patterns(".lock"))
        client = QdrantClient(path=str(copy_path))
        try:
            need(sha((copy_path / "points").read_bytes()) == dense_sha, "DENSE_SHA_MISMATCH")
            points = client.query_points(collection, vector)
        finally:
            client.close()
    documents = list(rows(docs_path))
    context = "\\n".join(documents[i] for i in points)
    for row in rows(postings_path):
        context += row
    return {"top10": points, "context_sha256": sha(context.encode()), "text": context}

def generate():
    raise AssertionError("generation is outside this fixture")
'''


class SnapshotReuseTest(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.scratch = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.root = self.scratch / "repo"
        self.snapshot = self.root / "qdrant"
        self.snapshot.mkdir(parents=True)
        self.points = self.snapshot / "points"
        self.points.write_bytes(b"canonical fixture snapshot")
        self.log = StringIO()
        self.stack.enter_context(redirect_stderr(self.log))
        self.handles = []
        self.active = 0
        self.peak = 0

    def new_client(self, path):
        owner = self

        class Client:
            def query_points(self, collection, vector):
                assert self.directory.is_dir()
                return [(vector + offset) % 16 for offset in range(10)]

            def close(self):
                assert self.directory.is_dir()
                owner.active -= 1

        client = Client()
        client.directory = Path(path)
        self.active += 1
        self.peak = max(self.peak, self.active)
        self.handles.append(weakref.ref(client))
        return client

    def test_generated_overlay_matches_cold_top10_and_context_on_100_queries(self):
        engine = prepare_engine(FIXTURE_ENGINE, "synthetic_engine.py")
        engine["QdrantClient"] = self.new_client
        (self.root / "docs.json").write_text(
            "[" + ",".join(f'"fixture-{i}"' for i in range(16)) + "]"
        )
        (self.root / "postings.json").write_text('["fixture-postings"]')
        expected = [engine["_retrieve_cold"](self.root, self.root, str(i)) for i in range(100)]
        with ExitStack() as resources:
            initialize_retrieval(engine, self.root, self.root, resources)
            actual = [engine["retrieve_context"](self.root, self.root, str(i)) for i in range(100)]
            self.assertEqual(expected, actual)
            self.assertEqual(len(self.handles), 101)
            self.assertEqual(self.active, 1)
        gc.collect()
        self.assertEqual(self.active, 0)
        self.assertEqual(self.peak, 1)
        self.assertTrue(all(ref() is None for ref in self.handles))
        self.assertEqual(list(self.scratch.glob("nb23-c013-*")), [])

    def test_changed_source_revalidates_and_fallback_keeps_engine_verification(self):
        engine = prepare_engine(FIXTURE_ENGINE, "synthetic_engine.py")
        engine["QdrantClient"] = self.new_client
        (self.root / "docs.json").write_text('["doc","doc","doc","doc","doc","doc","doc","doc",'
                                              '"doc","doc","doc","doc","doc","doc","doc","doc"]')
        (self.root / "postings.json").write_text("[]")
        with ExitStack() as resources:
            initialize_retrieval(engine, self.root, self.root, resources)
            self.points.write_bytes(b"bad snapshot")
            with self.assertRaisesRegex(ValueError, "DENSE_SHA_MISMATCH"):
                engine["retrieve_context"](self.root, self.root, "one")
            self.assertEqual(self.active, 0)
            self.points.write_bytes(b"canonical fixture snapshot")
            engine["retrieve_context"](self.root, self.root, "two")
            self.assertEqual(self.active, 1)
        self.assertIn("verification_fallback", self.log.getvalue())

    def test_concurrent_leases_and_version_replacements_keep_one_handle(self):
        cache = SnapshotCache()
        self.addCleanup(cache.close)

        def opener(_, resources):
            handle = self.new_client(self.snapshot)
            resources.callback(handle.close)
            return handle

        def use(version):
            with cache.lease(self.snapshot, version, opener) as client:
                return client.query_points("fixture", 0)

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(list(pool.map(use, [0] * 100)), [list(range(10))] * 100)
        self.assertEqual(len(self.handles), 1)
        for i in range(1, 21):
            use(i)
        cache.close()
        gc.collect()
        self.assertEqual(self.peak, 1)
        self.assertTrue(all(ref() is None for ref in self.handles))

    def test_candidate_ranking_is_shared_by_cold_and_reused_overlay(self):
        source = FIXTURE_ENGINE.replace(
            '    documents = list(rows(docs_path))',
            """    quota = list(range(16))
    local = points + [cid for cid in quota if cid not in points]
    char_rank = [8, 6, 10, 11, 12, 3, 4, 14, 9, 7, 2, 15, 5, 0, 1, 13]
    final_scores = collections.defaultdict(float)
    top = quota[:10]
    need(len(set(top)) == 10, "FINAL_TOP10_INCOMPLETE")
    points = top
    documents = list(rows(docs_path))""",
        )
        engine = prepare_engine(source, "synthetic_engine.py", spec03e=True)
        engine["QdrantClient"] = self.new_client
        (self.root / "docs.json").write_text(
            "[" + ",".join(f'"fixture-{i}"' for i in range(16)) + "]"
        )
        (self.root / "postings.json").write_text('["fixture-postings"]')
        cold = [engine["_retrieve_cold"](self.root, self.root, str(i)) for i in range(100)]
        self.assertTrue(any(row["top10"] != list(range(10)) for row in cold))
        with ExitStack() as resources:
            initialize_retrieval(engine, self.root, self.root, resources)
            reused = [engine["retrieve_context"](self.root, self.root, str(i)) for i in range(100)]
            self.assertEqual(cold, reused)
            self.assertEqual(self.active, 1)
        self.assertEqual(self.active, 0)
        self.assertEqual(self.peak, 1)

    def test_optional_real_qdrant_top10_and_context_with_one_live_copy(self):
        try:
            from qdrant_client import QdrantClient, models
        except ImportError:
            self.skipTest("qdrant-client unavailable in the App-only environment")
        source = self.root / "local-qdrant"
        with ExitStack() as setup:
            client = QdrantClient(path=str(source))
            setup.callback(client.close)
            client.create_collection("fixture", vectors_config=models.VectorParams(
                size=2, distance=models.Distance.DOT))
            client.upsert("fixture", [
                models.PointStruct(id=i, vector=[float(i), float((i * i) % 31)],
                                   payload={"text": f"document {i}"})
                for i in range(24)
            ])

        import hashlib
        import shutil
        import resource

        def open_copy(path, resources):
            directory = resources.enter_context(tempfile.TemporaryDirectory(dir=self.scratch))
            target = Path(directory) / "qdrant"
            shutil.copytree(path, target, ignore=shutil.ignore_patterns(".lock"))
            client = QdrantClient(path=str(target))
            resources.callback(client.close)
            return client

        def result(client, index):
            points = client.query_points(
                "fixture", query=[1.0, index / 101.0], limit=10, with_payload=True
            ).points
            context = "\n".join(point.payload["text"] for point in points)
            return [point.id for point in points], hashlib.sha256(context.encode()).hexdigest()

        cold = []
        for index in range(100):
            with ExitStack() as resources:
                cold.append(result(open_copy(source, resources), index))
        cache = SnapshotCache()
        self.addCleanup(cache.close)
        with cache.lease(source, "fixture-v1", open_copy) as client:
            result(client, 0)
        max_rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        reused = []
        for index in range(100):
            with cache.lease(source, "fixture-v1", open_copy) as current:
                self.assertIs(current, client)
                reused.append(result(current, index))
        max_rss_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        self.assertEqual(cold, reused)
        self.assertEqual(len(list(self.scratch.glob("*/qdrant"))), 2)
        cache.close()
        self.assertEqual(len(list(self.scratch.glob("*/qdrant"))), 1)
        rss_delta_kib = (max_rss_after - max_rss_before) // (1024 if sys.platform == "darwin" else 1)
        self.assertLess(rss_delta_kib, 32 * 1024)
        print(f"QDRANT_FIXTURE_PARITY=100/100 PEAK_RSS_GROWTH_KIB={rss_delta_kib}")

class Spec03ERankingTests(unittest.TestCase):
    def test_frozen_fusion_and_single_rank_ten_promotion(self):
        quota = list("abcdefghijklmnop")
        character = list("igklmdeojhcpfabn")
        self.assertEqual(spec03e_top10(quota, [], character), list("abcdegifhk"))
        self.assertEqual(spec03e_top10(quota, list("agjnkcpfhlioedbm"), character),
                         list("abcdegifhj"))
        # ONNX prefers n over the tail, but quota does not.
        self.assertEqual(spec03e_top10(quota, list("nk"), character), list("abcdegifhk"))

    def test_engine_anchor_mismatch_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "SPEC03E_FUSION_ANCHOR_MISMATCH"):
            prepare_engine(FIXTURE_ENGINE, "fixture.py", spec03e=True)
