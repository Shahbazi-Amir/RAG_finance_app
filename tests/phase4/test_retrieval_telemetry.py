import json
import logging
from time import monotonic
from unittest.mock import patch

from src.phase3.rag_runtime.arvan_live_dispatch import ArvanLiveDispatch
from src.phase3.rag_runtime.staging_invited_result_fixture import InvitedBinding
from src.phase4.orchestrator.retrieval_telemetry import retrieval_observation


def binding():
    return InvitedBinding("private-owner", "1" * 64, 0, 0, None, "conversation",
                          "client", "key12345", "a" * 32, "b" * 32, "c" * 32)


def test_missing_scores_and_invalid_values_are_explicit():
    source = {"question": "PRIVATE_QUESTION", "top10": [
        {"position": 1, "chunk_id": "chunk:fixture:1", "score": .42, "onnx_score": -2.5,
         "text": "PRIVATE_TEXT"},
        {"position": 2, "chunk_id": "chunk:fixture:2"},
        {"position": 8, "chunk_id": "private text with spaces", "score": float("nan"),
         "rrf_score": True, "bm25_score": 10 ** 500, "dense_score": "0.5"},
    ]}
    record = retrieval_observation(binding(), source, "f" * 64)
    assert record["trace_id"] == "c" * 32
    assert record["retrieval_fingerprint"] == "f" * 64
    assert record["top10_count"] == 3 and record["scored_rows"] == 1
    assert record["rows"][0]["scores"] == {"score": .42, "onnx_score": -2.5}
    assert record["rows"][1]["score_availability"] == "unavailable"
    assert record["rows"][2]["chunk_id"] is None
    assert record["invalid_scores"] == 4 and record["invalid_positions"] == 1
    encoded = json.dumps(record, allow_nan=False)
    assert all(value not in encoded for value in ("PRIVATE_QUESTION", "PRIVATE_TEXT", "private-owner", "private text"))


def test_frozen_source_without_scores_and_bounded_top10():
    rows = [{"position": rank, "chunk_id": f"chunk:{rank}"} for rank in range(1, 13)]
    result = retrieval_observation(binding(), {"top10": rows})
    assert result["rows_truncated"] and len(result["rows"]) == 10
    assert result["top10_count"] == 12 and result["scored_rows"] == 0
    assert all(row["score_availability"] == "unavailable" for row in result["rows"])
    missing = retrieval_observation(binding(), {"question": "PRIVATE"})
    assert missing["top10_availability"] == "unavailable"
    assert missing["top10_count"] is None and missing["rows"] == []


def test_dispatcher_logs_validated_tool_response_and_does_not_change_generation(caplog):
    attempt = binding()
    source = {"question": "PRIVATE_QUESTION", "top10": [{"position": 1, "chunk_id": "chunk:1", "rrf_score": .1}]}
    service = ArvanLiveDispatch(None, lambda *_: None, orchestrator=object())
    service.retrieval_fingerprint = "d" * 64
    try:
        caplog.set_level(logging.INFO)
        with patch.object(service, "_deadline", return_value=monotonic() + 30), \
             patch.object(service, "_exchange", return_value={"attempt_id": attempt.attempt_id, "source": source}), \
             patch.object(service, "_submit") as submit:
            service._retrieve("key", attempt, "message", source["question"], (), True)
        payload = next(message.split(" ", 1)[1] for message in caplog.messages
                       if message.startswith("PHASE4_RETRIEVAL_TELEMETRY "))
        record = json.loads(payload)
        assert record["trace_id"] == attempt.attempt_trace_id
        assert record["rows"][0]["scores"] == {"rrf_score": .1}
        assert "PRIVATE_QUESTION" not in payload
        assert submit.call_args.args[5] is source
    finally:
        service.close()


def test_optional_telemetry_failure_does_not_block_retrieval():
    attempt = binding()
    source = {"question": "PRIVATE", "top10": []}
    service = ArvanLiveDispatch(None, lambda *_: None, orchestrator=object())
    try:
        with patch.object(service, "_deadline", return_value=monotonic() + 30), \
             patch.object(service, "_exchange", return_value={"attempt_id": attempt.attempt_id, "source": source}), \
             patch("src.phase4.orchestrator.retrieval_telemetry.emit_retrieval_observation",
                   side_effect=RuntimeError("PRIVATE_DIAGNOSTIC")), \
             patch.object(service, "_submit") as submit:
            service._retrieve("key", attempt, "message", source["question"], (), True)
        assert submit.call_args.args[5] is source
    finally:
        service.close()
