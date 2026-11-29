"""Private operational timings without question, result or credential text."""
from contextlib import closing
import sqlite3

from src.phase3.rag_runtime.arvan_turn_policy import private_database


STAGES = ("queue_ms", "retrieval_ms", "generation_ms", "contract_gate_ms", "save_ms", "rewrite_ms")
OUTCOMES = frozenset({
    "ANSWER", "NO_ANSWER", "CONVERSATIONAL", "ENGINE_BUSY", "LIVE_TIMEOUT",
    "LIVE_QUEUE_ERROR", "LIVE_QUEUE_TIMEOUT", "LIVE_PROVIDER_ERROR",
    "LIVE_EXECUTION_ERROR", "LIVE_SAVE_ERROR", "CONTRACT_GATE_HELD",
})


REASONING_REVIEW_REASONS = (
    "REASONING_USAGE_INVALID", "REASONING_COUNT_INVALID", "REASONING_TOKENS_NONZERO",
    "REASONING_COUNT_MISSING", "REASONING_CONTENT_PRESENT",
)

REVIEW_REASONS = frozenset({
    "RETURNED_MODEL_REVIEW", "REASONING_MISSING_OR_NONZERO",
    "PRODUCER_EVIDENCE_OR_FORMAT", "INVALID_PROJECTION", *REASONING_REVIEW_REASONS,
})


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

    def finish(self, correlation, outcome, *, review_reason=None):
        if outcome not in OUTCOMES:
            raise ValueError("unknown telemetry outcome")
        if review_reason is not None and (outcome != "CONTRACT_GATE_HELD" or review_reason not in REVIEW_REASONS):
            raise ValueError("unknown review reason")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE telemetry SET outcome=?,review_reason=?,finished_at=CURRENT_TIMESTAMP "
                       "WHERE correlation=? AND finished_at IS NULL", (outcome, review_reason, correlation))
