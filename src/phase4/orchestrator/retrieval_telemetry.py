"""Bounded diagnostics for the frozen retrieval Tool's actual response."""

import json
import logging
import math
import re


_SCHEMA = "phase4.retrieval_telemetry.v1"
_CHUNK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_FINGERPRINT = re.compile(r"[0-9a-f]{64}")
_SCORE_FIELDS = (
    "score", "final_score", "rrf_score", "rerank_score", "onnx_score",
    "dense_score", "sparse_score", "bm25_score", "char_score",
)
_MAX_ROWS = 10


def retrieval_observation(binding, source, worker_fingerprint=None):
    """Project only identifiers, ranks and finite numeric score fields.

    Score types are preserved by name. A missing score is not a zero or an
    inferred similarity. The top10 list order is the observed retrieval rank.
    """
    top = source.get("top10") if isinstance(source, dict) else None
    rows = []
    invalid_positions = 0
    invalid_scores = 0
    if isinstance(top, list):
        for rank, row in enumerate(top[:_MAX_ROWS], 1):
            if not isinstance(row, dict):
                row = {}
            chunk = row.get("chunk_id")
            chunk_id = chunk if isinstance(chunk, str) and _CHUNK_ID.fullmatch(chunk) else None
            if "position" in row and (type(row["position"]) is not int or row["position"] != rank):
                invalid_positions += 1
            scores = {}
            for field in _SCORE_FIELDS:
                if field not in row:
                    continue
                value = row[field]
                if type(value) in (float, int) and abs(value) <= 1_000_000_000 and math.isfinite(value):
                    scores[field] = value
                else:
                    invalid_scores += 1
            rows.append({
                "rank": rank, "chunk_id": chunk_id, "scores": scores,
                "score_availability": "available" if scores else "unavailable",
            })
    fingerprint = worker_fingerprint if isinstance(worker_fingerprint, str) and _FINGERPRINT.fullmatch(worker_fingerprint) else None
    return {
        "schema": _SCHEMA,
        "trace_id": binding.attempt_trace_id,
        "request_id": binding.attempt_request_id,
        "attempt_id": binding.attempt_id,
        "retrieval_fingerprint": fingerprint,
        "top10_availability": "available" if isinstance(top, list) else "unavailable",
        "top10_count": len(top) if isinstance(top, list) else None,
        "rows_truncated": isinstance(top, list) and len(top) > _MAX_ROWS,
        "scored_rows": sum(bool(row["scores"]) for row in rows),
        "invalid_positions": invalid_positions,
        "invalid_scores": invalid_scores,
        "rows": rows,
    }


def emit_retrieval_observation(binding, source, worker_fingerprint=None):
    record = retrieval_observation(binding, source, worker_fingerprint)
    logging.getLogger(__name__).info(
        "PHASE4_RETRIEVAL_TELEMETRY %s",
        json.dumps(record, ensure_ascii=True, separators=(",", ":"), allow_nan=False),
    )
