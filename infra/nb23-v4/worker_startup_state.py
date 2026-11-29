"""CP45 isolated Worker overlay. Retain checked inputs for one Worker lifetime."""

from collections import defaultdict
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import resource
import stat
import sys
from threading import RLock
import textwrap


def snapshot_signature(path):
    """Track mounted snapshot changes without rereading all vectors on a hit."""
    digest = hashlib.sha256()

    def add(entry):
        info = entry.lstat()
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
            raise ValueError("UNSUPPORTED_SNAPSHOT_ENTRY")
        digest.update(repr((str(entry.relative_to(path)), info.st_dev, info.st_ino,
                            info.st_mode, info.st_size, info.st_mtime_ns,
                            info.st_ctime_ns)).encode())
        if stat.S_ISDIR(info.st_mode):
            for child in sorted(entry.iterdir()):
                if child.name != ".lock":
                    add(child)

    add(path)
    return digest.digest()


class SnapshotCache:
    """One verified private Qdrant copy per worker, leased serially."""

    def __init__(self):
        self._lock = RLock()
        self._resources = ExitStack()
        self._key = None
        self._failed_key = None
        self._client = None
        self._hits = 0

    def _report(self, outcome):
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            peak //= 1024
        print(json.dumps({"event": "qdrant_snapshot", "outcome": outcome,
                          "active_handles": int(self._client is not None),
                          "hits": self._hits, "peak_rss_kib": peak}),
              file=sys.stderr, flush=True)

    def _close_current(self):
        self._client = self._key = None
        self._resources.close()

    def close(self):
        with self._lock:
            self._close_current()
            self._report("closed")

    @contextmanager
    def lease(self, path, version, open_verified):
        with self._lock:
            try:
                # Keep the original path in the key and follow a deliberate mount
                # alias. Reject symlinks within the tree copied into scratch.
                resolved = path.resolve(strict=True)
                key = (path, resolved, version, snapshot_signature(resolved))
            except (OSError, ValueError, RuntimeError):
                if self._client is not None:
                    self._close_current()
                if self._failed_key != "unavailable":
                    self._failed_key = "unavailable"
                    self._report("source_unavailable")
                yield None
                return
            if key != self._key:
                self._close_current()
                if key != self._failed_key:
                    with ExitStack() as candidate:
                        try:
                            client = open_verified(resolved, candidate)
                            if path.resolve(strict=True) != resolved or snapshot_signature(resolved) != key[-1]:
                                raise RuntimeError("SNAPSHOT_CHANGED_DURING_OPEN")
                        except Exception:
                            self._failed_key = key
                            self._report("verification_fallback")
                        else:
                            self._resources = candidate.pop_all()
                            self._client, self._key = client, key
                            self._failed_key = None
                            self._report("opened")
            else:
                self._hits += 1
                if self._hits == 1 or self._hits % 100 == 0:
                    self._report("reused")
            yield self._client


def overlay_source(source):
    """Move setup from the byte-pinned engine while retaining its scoring code."""
    header, retrieval = source.split("def retrieve_context(root, outputs, question):\n", 1)
    retrieval, rest = retrieval.split("\ndef generate(", 1)
    setup, query = retrieval.split('    stage("ساخت بردار E5 برای سؤال تازه")', 1)
    query = '    stage("ساخت بردار E5 برای سؤال تازه")' + query
    setup = setup.replace('    question_sha = sha(question.encode("utf-8"))\n', "", 1)
    embedding, dense = query.split("    dense_path = ", 1)
    dense = "    dense_path = " + dense
    copy, dense = dense.split("            points = client.query_points(", 1)
    dense_query, tail = dense.split("        finally:\n            client.close()\n", 1)
    dense_query = "            points = client.query_points(" + dense_query

    copy, validate = copy.split("    with tempfile.TemporaryDirectory", 1)
    _, validate = validate.split("        try:\n", 1)
    setup += copy + """    def open_verified(source_path, resources):
        directory = resources.enter_context(
            tempfile.TemporaryDirectory(prefix="nb23-c013-", dir=root.parent)
        )
        copy_path = Path(directory) / "qdrant"
        shutil.copytree(source_path, copy_path, symlinks=True, ignore=shutil.ignore_patterns(".lock"))
        _snapshot_signature(copy_path)
        client = QdrantClient(path=str(copy_path))
        resources.callback(client.close)
"""
    setup += textwrap.indent(textwrap.dedent(validate), "        ")
    setup += "        return client\n"
    setup += """    documents = tuple(rows(docs_path))
    postings = tuple(rows(postings_path))
"""

    bindings = (
        "manifest_sha", "dense_sha", "collection", "embedding_id", "embedding_revision",
        "need", "stage", "sha", "chunks", "cfg", "analyzer", "stopwords", "np",
        "reranker", "documents", "postings",
    )
    setup += "    return {" + ", ".join(f'{name!r}: {name}' for name in (*bindings, "root", "outputs", "dense_path", "open_verified")) + "}\n"
    use_setup = "    started = time.monotonic()\n"
    use_setup += "".join(f'    {name} = _startup_state["{name}"]\n' for name in bindings)
    use_setup += '    question_sha = sha(question.encode("utf-8"))\n'
    tail = tail.replace("    documents = list(rows(docs_path))\n", "", 1)
    tail = tail.replace("for row in rows(postings_path):", "for row in postings:", 1)
    reuse = """def retrieve_context(root, outputs, question):
    state = _startup_state
    if (root.resolve(), outputs.resolve()) == (state["root"], state["outputs"]):
        version = (state["dense_sha"], state["collection"])
        with _snapshot_cache.lease(state["dense_path"], version, state["open_verified"]) as client:
            if client is not None:
                return _retrieve_reused(root, outputs, question, client)
    return _retrieve_cold(root, outputs, question)

"""
    return (
        header + "def _retrieve_cold(root, outputs, question):\n" + retrieval
        + "\n" + reuse + "def _prepare_cp45_retrieval(root, outputs, resources):\n" + setup
        + "\ndef _retrieve_reused(root, outputs, question, client):\n" + use_setup + embedding
        + textwrap.indent(textwrap.dedent(dense_query), "    ") + tail
        + "\ndef generate(" + rest
    )


def spec03e_top10(quota, onnx, character):
    scores = defaultdict(float)
    for order, weight in ((quota, 0.8), (character, 1 - 0.8)):
        for rank, candidate in enumerate(order, 1):
            scores[candidate] += weight / (10 + rank)
    top = sorted(scores, key=lambda candidate: (-scores[candidate], candidate))[:10]
    if len(top) != 10:
        return top
    quota_rank = {candidate: rank for rank, candidate in enumerate(quota)}
    onnx_rank = {candidate: rank for rank, candidate in enumerate(onnx)}
    tail = top[-1]
    for candidate in onnx[:10]:
        if (candidate not in top and tail in onnx_rank
                and onnx_rank[candidate] < onnx_rank[tail]
                and quota_rank[candidate] < quota_rank[tail]):
            return top[:9] + [candidate]
    return top


def _spec03e_source(source):
    start = "    final_scores = collections.defaultdict(float)"
    end = '    need(len(set(top)) == 10, "FINAL_TOP10_INCOMPLETE")'
    if source.count(start) != 1 or source.count(end) != 1:
        raise ValueError("SPEC03E_FUSION_ANCHOR_MISMATCH")
    before, remainder = source.split(start)
    _, after = remainder.split(end)
    return before + "    top = _spec03e_top10(quota, local, char_rank)\n" + end + after


def prepare_engine(source, filename, *, spec03e=False):
    if spec03e:
        source = _spec03e_source(source)

    namespace = {"__name__": "<run_path>", "__file__": str(filename),
                 "_snapshot_signature": snapshot_signature,
                 "_spec03e_top10": spec03e_top10}
    exec(compile(overlay_source(source), str(filename), "exec"), namespace)
    return namespace


def initialize_retrieval(engine, repo, artifacts, resources):
    state = engine["_prepare_cp45_retrieval"](repo.resolve(), artifacts.resolve(), resources)
    engine["_startup_state"] = state
    cache = SnapshotCache()
    engine["_snapshot_cache"] = cache
    resources.callback(cache.close)
    with cache.lease(state["dense_path"], (state["dense_sha"], state["collection"]),
                     state["open_verified"]):
        pass
