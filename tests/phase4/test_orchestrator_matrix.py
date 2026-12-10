import json
import logging
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.phase3.rag_runtime.arvan_live_dispatch import (
    ArvanLiveDispatch,
    CommittedDispatchPermit,
    LiveAnswerStore,
    rewrite_follow_up,
)
from src.phase4.orchestrator import Orchestrator


TURNS = ({"question": "صندوق اضطراری چیست؟", "answer": "ذخیرهٔ هزینه‌های ضروری است."},)


def make_router(transport):
    return Orchestrator(model="offline-model", transport=transport,
                        rewrite_follow_up=rewrite_follow_up)


@pytest.mark.parametrize(
    "question,turns,action,intent,preflight",
    [
        ("چه میکنی؟", (), "DIRECT_REPLY", "GREETING_SMALLTALK", False),
        ("کی هستی؟", (), "DIRECT_REPLY", "IDENTITY_CAPABILITIES", False),
        ("چرا؟", (), "CLARIFY", "INCOMPLETE_OR_AMBIGUOUS", False),
        ("۱", (), "CLARIFY", "INCOMPLETE_OR_AMBIGUOUS", True),
        ("؟", (), "CLARIFY", "INCOMPLETE_OR_AMBIGUOUS", True),
        ("👍", (), "CLARIFY", "INCOMPLETE_OR_AMBIGUOUS", True),
        ("", (), "CLARIFY", "INCOMPLETE_OR_AMBIGUOUS", True),
        ("چرا؟", TURNS, "CALL_RAG", "FOLLOW_UP_RAG", False),
        ("طرز تهیه قورمه‌سبزی", (), "DIRECT_REPLY", "OUT_OF_SCOPE", False),
        ("الان طلا بخرم یا دلار؟", (), "DIRECT_REPLY", "INVESTMENT_SIGNAL_GUARDRAIL", False),
        ("سواد مالی چیست؟", (), "CALL_RAG", "FINANCIAL_KB", False),
        ("قسطم زیاده؟", (), "CLARIFY", "PERSONAL_CALC_NEEDED", False),
    ],
)
def test_routing_matrix(question, turns, action, intent, preflight):
    query = "چرا داشتن صندوق اضطراری مهم است؟" if turns else question
    flag = "NO_SIGNAL" if intent == "INVESTMENT_SIGNAL_GUARDRAIL" else None
    content = json.dumps({
        "action": action, "intent": intent,
        "reply_text": "در زمینهٔ سلامت مالی کمک می‌کنم." if action != "CALL_RAG" else None,
        "standalone_query": query if action == "CALL_RAG" else None,
        "safety_flag": flag,
    })
    transport = Mock(return_value="```json\n" + content + "\n```")
    decision = make_router(transport).route(question, turns, trace_id="matrix")
    assert (decision.action, decision.intent, decision.safety_flag) == (action, intent, flag)
    assert not decision.fallback_used
    if preflight:
        transport.assert_not_called()
        assert decision.latency_ms < 5
    else:
        transport.assert_called_once()
        payload, timeout = transport.call_args.args
        assert (payload["model"], payload["temperature"], payload["max_tokens"], timeout) == (
            "offline-model", 0, 240, 6)
        assert json.loads(payload["messages"][1]["content"]) == {
            "question": question, "turns": list(turns)}
    if action == "CALL_RAG":
        assert decision.standalone_query == query
    else:
        assert decision.reply_text


@pytest.mark.parametrize("turns", [(), TURNS])
@pytest.mark.parametrize("response", [
    TimeoutError(), OSError(), "{broken", '{"action":"UNKNOWN","intent":"FINANCIAL_KB"}',
    json.dumps({"action": "CALL_RAG", "intent": "FINANCIAL_KB", "standalone_query": "مالی\nآموزشی"}),
    json.dumps({"action": "DIRECT_REPLY", "intent": "OUT_OF_SCOPE", "reply_text": "ب" * 601}),
    '{"action":"CALL_RAG","action":"DIRECT_REPLY","intent":"FINANCIAL_KB"}',
])
def test_fail_safe(response, turns, caplog):
    transport = Mock(side_effect=response) if isinstance(response, Exception) else Mock(return_value=response)
    question = "چرا لازم است؟"
    with caplog.at_level(logging.INFO):
        decision = make_router(transport).route(question, turns, trace_id="fallback-trace")
    assert decision.action == "CALL_RAG"
    assert decision.intent == ("FOLLOW_UP_RAG" if turns else "FINANCIAL_KB")
    assert decision.fallback_used
    assert decision.standalone_query == (rewrite_follow_up(question, turns) if turns else question)
    fallback, audit = [record.getMessage() for record in caplog.records]
    assert fallback.startswith("PHASE4_ORCHESTRATOR_FALLBACK ")
    event, fields = audit.split(" ", 1)
    assert event == "PHASE4_ORCHESTRATOR_DECISION"
    assert json.loads(fields) == {
        "trace_id": "fallback-trace", "action": decision.action, "intent": decision.intent,
        "latency_ms": decision.latency_ms, "fallback_used": True, "memory_turns": len(turns),
    }
    assert question not in caplog.text


def test_long_input_skips_model():
    transport = Mock()
    question = "پرسش مالی " * 150
    decision = make_router(transport).route(question)
    transport.assert_not_called()
    assert (decision.action, decision.intent, decision.fallback_used) == (
        "CALL_RAG", "FINANCIAL_KB", True)
    assert 4 <= len(decision.standalone_query) <= 500


@pytest.fixture
def dispatch_request():
    permit = Mock(spec=CommittedDispatchPermit)
    permit.binding = SimpleNamespace(engine_request_id="attempt", product_request_id="request",
                                     trace_id="trace")
    permit.owner_id = "owner"
    binding = SimpleNamespace(
        attempt_id="attempt", attempt_request_id="request", attempt_trace_id="trace",
        owner_user_id="owner", resolved_conversation_id="conversation", digest=lambda: "key",
    )
    return permit, binding


@pytest.mark.parametrize("action,intent,outcome", [
    ("DIRECT_REPLY", "GREETING_SMALLTALK", "CONVERSATIONAL"),
    ("CLARIFY", "INCOMPLETE_OR_AMBIGUOUS", "CLARIFICATION"),
])
def test_fast_path_is_durable_without_worker_or_cache(tmp_path, dispatch_request, action, intent, outcome):
    permit, binding = dispatch_request
    reply = "لطفاً پرسش مالی خود را بگویید."
    transport = Mock(return_value=json.dumps({"action": action, "intent": intent, "reply_text": reply}))
    dispatch = ArvanLiveDispatch(Path("unused.sock"), Mock(), LiveAnswerStore(tmp_path),
                                 orchestrator=make_router(transport))
    dispatch._exchange = Mock()
    dispatch.cache = Mock()
    completed = Event()
    try:
        slot = ("owner", "conversation")
        assert dispatch.reserve_slot(slot)
        dispatch.enqueue(permit, binding, "پرسش", "message", slot=slot,
                         on_complete=lambda *_: completed.set())
        assert completed.wait(2)
        assert dispatch.store.read("owner", "conversation", ("message",))["message"] == (
            "attempt", {"state": "READY", "outcome": outcome, "claims": [], "reply": reply})
        dispatch._exchange.assert_not_called()
        dispatch.cache.lookup.assert_not_called()
        dispatch.cache.save.assert_not_called()
    finally:
        dispatch.close()


@pytest.mark.parametrize("turns,intent", [((), "FINANCIAL_KB"), (TURNS, "FOLLOW_UP_RAG")])
def test_rag_uses_rewritten_query_and_contextual_cache_policy(dispatch_request, turns, intent):
    permit, binding = dispatch_request
    query = "صندوق اضطراری چه کاربردی دارد؟"
    transport = Mock(return_value=json.dumps({
        "action": "CALL_RAG", "intent": intent, "standalone_query": query,
    }))
    dispatch = ArvanLiveDispatch(Path("unused.sock"), Mock(), orchestrator=make_router(transport))
    dispatch.cache = Mock()
    dispatch.cache.version = "test-cache"
    dispatch.cache.lookup.return_value = (None, "cache_miss", "TEST")
    completed = Event()
    dispatch._retrieve = Mock(side_effect=lambda *_: completed.set())
    try:
        slot = ("owner", "conversation")
        assert dispatch.reserve_slot(slot)
        dispatch.enqueue(permit, binding, "مثال بزن", "message", turns, slot=slot)
        assert completed.wait(2)
        dispatch._retrieve.assert_called_once_with("key", binding, "message", query, turns, not turns)
        assert dispatch.cache.lookup.call_args.args == (query,)
        assert dispatch.cache.lookup.call_args.kwargs["contextual"] is bool(turns)
    finally:
        dispatch.close()
