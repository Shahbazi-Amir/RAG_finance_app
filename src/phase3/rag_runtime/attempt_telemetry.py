"""Private operational timings without question, result or credential text."""
from contextlib import closing
import sqlite3
from urllib.error import HTTPError, URLError

from src.phase3.rag_runtime.arvan_turn_policy import private_database
from src.phase3.rag_runtime.provider_generation import (
    NON_REASONING_REVIEW, PROVIDER_ENVELOPE_ISSUES, USAGE_REVIEW_REASONS,
)


STAGES = ("queue_ms", "retrieval_ms", "generation_ms", "contract_gate_ms", "save_ms", "rewrite_ms")
OUTCOMES = frozenset({
    "ANSWER", "NO_ANSWER", "CLARIFICATION", "CONVERSATIONAL", "ENGINE_BUSY", "LIVE_TIMEOUT",
    "LIVE_QUEUE_ERROR", "LIVE_QUEUE_TIMEOUT", "LIVE_PROVIDER_ERROR",
    "LIVE_EXECUTION_ERROR", "LIVE_SAVE_ERROR", "CONTRACT_GATE_HELD", "USER_CANCELLED", "PLAN_QUOTA_EXCEEDED",
})


REASONING_REVIEW_REASONS = (
    "REASONING_USAGE_INVALID", "REASONING_COUNT_INVALID", "REASONING_TOKENS_NONZERO",
    "REASONING_COUNT_MISSING", "REASONING_CONTENT_PRESENT",
)

REVIEW_REASONS = frozenset({
    "RETURNED_MODEL_REVIEW", "REASONING_MISSING_OR_NONZERO",
    "ROLE_OR_FINISH_REVIEW", "USAGE_OR_OUTPUT_CAP_REVIEW", *USAGE_REVIEW_REASONS, NON_REASONING_REVIEW,
    "PRODUCER_EVIDENCE_OR_FORMAT", "INVALID_PROJECTION", "ANSWER_TEXT_MISSING", "ANSWER_BODY_MISSING_AFTER_PROJECTION", "VERIFIED_SOURCE_MISSING", *REASONING_REVIEW_REASONS,
    *PROVIDER_ENVELOPE_ISSUES, "OUTPUT_NOT_VALID_JSON", "OUTPUT_SCHEMA_INVALID", "NO_ANSWER_HAS_CLAIMS",
    "INVALID_OUTCOME_OR_MISSING_CLAIM_CITATIONS", "CITATION_FIELDS_MISSING_OR_INVALID",
    "TEXT_MISSING", "SOURCE_OUT_OF_RANGE", "QUOTE_MISSING", "QUOTE_NOT_IN_REFERENCED_CHUNK",
})


GENERATION_ERROR_KINDS = frozenset({
    "HTTPError", "TimeoutError", "URLError", "ConnectionError", "OSError",
    "ValueError", "JSONDecodeError", "KeyError", "TypeError", "RuntimeError",
    "IncompleteRead", "RemoteDisconnected", "SSLError", "OTHER_EXCEPTION",
})


def generation_failure(exc):
    """Reduce an exception to bounded operator telemetry, without its message."""
    from http.client import IncompleteRead, RemoteDisconnected
    from json import JSONDecodeError
    from ssl import SSLError

    if isinstance(exc, HTTPError):
        status = exc.code if type(exc.code) is int and 100 <= exc.code <= 599 else None
        return "LIVE_PROVIDER_ERROR", "HTTPError", status
    cause = exc.reason if isinstance(exc, URLError) else exc
    for kind in (TimeoutError, RemoteDisconnected, IncompleteRead, SSLError,
                 ConnectionError, JSONDecodeError, ValueError, KeyError, TypeError, RuntimeError, OSError):
        if isinstance(cause, kind):
            if kind is TimeoutError:
                return "LIVE_TIMEOUT", kind.__name__, None
            provider = isinstance(exc, URLError) or kind in (
                RemoteDisconnected, IncompleteRead, SSLError, ConnectionError)
            return ("LIVE_PROVIDER_ERROR" if provider else "LIVE_EXECUTION_ERROR"), kind.__name__, None
    if isinstance(exc, URLError):
        return "LIVE_PROVIDER_ERROR", "URLError", None
    return "LIVE_EXECUTION_ERROR", "OTHER_EXCEPTION", None


class AttemptTelemetry:
    def __init__(self, folder):
        self.path = private_database(folder, "attempt-telemetry.sqlite3")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS telemetry (
                correlation TEXT PRIMARY KEY, kind TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                finished_at TEXT, outcome TEXT, queue_ms INTEGER, retrieval_ms INTEGER,
                generation_ms INTEGER, contract_gate_ms INTEGER, save_ms INTEGER, rewrite_ms INTEGER
            )""")
            columns = {row[1] for row in db.execute("PRAGMA table_info(telemetry)")}
            if "review_reason" not in columns:
                db.execute("ALTER TABLE telemetry ADD COLUMN review_reason TEXT")
            if "error_kind" not in columns:
                db.execute("ALTER TABLE telemetry ADD COLUMN error_kind TEXT")
            if "provider_http_status" not in columns:
                db.execute("ALTER TABLE telemetry ADD COLUMN provider_http_status INTEGER")

    def start(self, correlation, *, kind="attempt"):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO telemetry(correlation,kind) VALUES (?,?) ON CONFLICT DO NOTHING",
                       (correlation, kind))

    def timing(self, correlation, stage, elapsed_seconds):
        if stage not in STAGES:
            raise ValueError("unknown telemetry stage")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(f"UPDATE telemetry SET {stage}=COALESCE({stage},0)+? WHERE correlation=?",
                       (max(0, round(elapsed_seconds * 1000)), correlation))

    def finish(self, correlation, outcome, *, review_reason=None,
               error_kind=None, provider_http_status=None):
        if outcome not in OUTCOMES:
            raise ValueError("unknown telemetry outcome")
        if review_reason is not None and (outcome != "CONTRACT_GATE_HELD" or review_reason not in REVIEW_REASONS):
            raise ValueError("unknown review reason")
        if error_kind is not None and error_kind not in GENERATION_ERROR_KINDS:
            raise ValueError("unknown generation error kind")
        if provider_http_status is not None and (error_kind != "HTTPError"
                or type(provider_http_status) is not int or not 100 <= provider_http_status <= 599):
            raise ValueError("invalid provider status")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE telemetry SET outcome=?,review_reason=?,error_kind=?,provider_http_status=?,"
                       "finished_at=CURRENT_TIMESTAMP WHERE correlation=? AND finished_at IS NULL",
                       (outcome, review_reason, error_kind, provider_http_status, correlation))
