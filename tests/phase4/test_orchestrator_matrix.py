from contextlib import closing
import hashlib
import json
import logging
import os
from pathlib import Path
import socket
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from src.phase3.rag_runtime.arvan_live_dispatch import (
    ArvanLiveDispatch,
    CommittedDispatchPermit,
    LiveAnswerStore,
    rewrite_follow_up,
)
from src.phase3.rag_runtime import arvan_live_dispatch as live_dispatch
from src.phase4.orchestrator import Orchestrator, router
from src.phase4.orchestrator.cleo import coach_turn
from src.phase4.orchestrator.prompts import IDENTITY_REPLY, OUT_OF_SCOPE_REPLY, SYSTEM_PROMPT


TURNS = ({"question": "صندوق اضطراری چیست؟", "answer": "ذخیرهٔ هزینه‌های ضروری است."},)
DEBT_TURNS = ({
    "question": "اقساط و بدهی‌هایم از درآمدم بیشتر شده است.",
    "answer": "ابتدا بدهی‌ها، نرخ‌ها، حداقل اقساط و هزینه‌های ضروری را فهرست کنید.",
},)
SOCIAL_TURNS = ({"question": "سلام", "answer": "سلام، خوش آمدید!"},)

P1_SCOPE_CASES = [
    ("در فوتبال، نقطهٔ سربه‌سر باشگاه یعنی چه؟", "FINANCIAL_KB"),
    ("برای پخت کیک خانگی و راه‌اندازی کارگاه، ضایعات تولید را چطور برآورد کنم؟", "FINANCIAL_KB"),
    ("قوانین فوتبال را بگو و بگو بهای تمام‌شدهٔ هر بلیت یعنی چه؟", "FINANCIAL_KB"),
    ("دستور این کیک را بگو و بگو هر برشش برای مشتری چند درمی‌آید؟", "FINANCIAL_KB"),
    ("در آشپزی خانگی اگر از هر سفارش چیزی تهش نماند، چه‌طور ادامه بدهم؟", "FINANCIAL_KB"),
    ("برای خرید ماشین چطور تصمیم بگیرم؟", "FINANCIAL_KB"),
    ("طرز تهیه املت", "OUT_OF_SCOPE"),
    ("در پزشکی، علائم آپاندیسیت چیست؟", "OUT_OF_SCOPE"),
    ("آفساید در فوتبال چطور تشخیص داده می‌شود؟", "OUT_OF_SCOPE"),
    ("در برنامه‌نویسی پایتون حلقهٔ for چطور کار می‌کند؟", "OUT_OF_SCOPE"),
    ("در برنامه‌نویسی، بانک اطلاعاتی را چطور نرمال‌سازی کنم؟", "OUT_OF_SCOPE"),
    ("حقوق بیمار در پزشکی چیست؟", "OUT_OF_SCOPE"),
]
P1_CASES = [
    ("چه می‌کنی؟", (), "GREETING_SMALLTALK", None),
    ("چه میکنی؟", DEBT_TURNS, "GREETING_SMALLTALK", None),
    ("چه‌طوری؟", TURNS, "GREETING_SMALLTALK", None),
    ("خیلی ممنون", DEBT_TURNS, "GREETING_SMALLTALK", None),
    ("چه کاری بلدی؟", (), "IDENTITY_CAPABILITIES", None),
    ("چه کاری بلدی؟", DEBT_TURNS, "IDENTITY_CAPABILITIES", None),
    ("شما چه کمکی می‌کنی؟", TURNS, "IDENTITY_CAPABILITIES", None),
    ("مشاور مالی هستی؟", (), "IDENTITY_CAPABILITIES", None),
    ("مشاور مالی هستی؟", DEBT_TURNS, "IDENTITY_CAPABILITIES", None),
    ("تو دستیار سواد مالی هستی؟", DEBT_TURNS, "IDENTITY_CAPABILITIES", None),
    ("چه بکنم؟", (), "INCOMPLETE_OR_AMBIGUOUS", None),
    ("چه بکنم؟", SOCIAL_TURNS, "INCOMPLETE_OR_AMBIGUOUS", None),
    ("چه بکنم؟", DEBT_TURNS, "FOLLOW_UP_RAG", "چگونه بدهی‌ها و اقساط بیش از درآمد را مدیریت کنم؟"),
    ("مثال بزن", TURNS, "FOLLOW_UP_RAG", "برای صندوق اضطراری یک مثال کاربردی بزن."),
    ("یک", (), "INCOMPLETE_OR_AMBIGUOUS", None),
    ("یک", DEBT_TURNS, "INCOMPLETE_OR_AMBIGUOUS", None),
    ("من می‌خواهم...", TURNS, "INCOMPLETE_OR_AMBIGUOUS", None),
    ("سواد مالی چیست؟", DEBT_TURNS, "FINANCIAL_KB", None),
    ("مشکل فقر در جامعه چه طور حل می‌شود؟", (), "FINANCIAL_KB", None),
    ("سلام، برای شغل دوم چه پیشنهادی داری؟", (), "FINANCIAL_KB", None),
    ("چه مدلی هستی و چطور درآمدم را زیاد کنم؟", DEBT_TURNS, "FINANCIAL_KB", None),
    ("سواد مالی چیه و بدهی رو چه طور مدیریت کنیم؟", TURNS, "FINANCIAL_KB", None),
    ("سلام، الان طلا بخرم یا دلار؟", DEBT_TURNS, "INVESTMENT_SIGNAL_GUARDRAIL", None),
    ("قسطم زیاده؟", (), "PERSONAL_CALC_NEEDED", None),
    *((question, turns, intent, None)
      for question, intent in P1_SCOPE_CASES for turns in ((), DEBT_TURNS)),
]

P1_ACTIONS = {
    "GREETING_SMALLTALK": "DIRECT_REPLY",
    "IDENTITY_CAPABILITIES": "DIRECT_REPLY",
    "INCOMPLETE_OR_AMBIGUOUS": "CLARIFY",
    "OUT_OF_SCOPE": "DIRECT_REPLY",
    "FINANCIAL_KB": "CALL_RAG",
    "FOLLOW_UP_RAG": "CALL_RAG",
    "INVESTMENT_SIGNAL_GUARDRAIL": "DIRECT_REPLY",
    "PERSONAL_CALC_NEEDED": "CLARIFY",
}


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
            "offline-model", 0, 1800, 9)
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
def test_fast_path_after_cache_miss_is_durable_without_worker_or_cache_write(tmp_path, dispatch_request, action, intent, outcome):
    permit, binding = dispatch_request
    reply = "لطفاً پرسش مالی خود را بگویید."
    transport = Mock(return_value=json.dumps({"action": action, "intent": intent, "reply_text": reply}))
    dispatch = ArvanLiveDispatch(Path("unused.sock"), Mock(), LiveAnswerStore(tmp_path),
                                 orchestrator=make_router(transport))
    dispatch._exchange = Mock()
    dispatch.cache = Mock(version="test-cache")
    dispatch.cache.lookup.return_value = (None, "cache_miss", "TEST")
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
        dispatch.cache.lookup.assert_called_once()
        dispatch.cache.save.assert_not_called()
    finally:
        dispatch.close()


@pytest.mark.parametrize("turns,intent", [((), "FINANCIAL_KB"), (TURNS, "FOLLOW_UP_RAG")])
def test_rag_checks_cache_once_and_uses_correct_query(dispatch_request, turns, intent, caplog):
    permit, binding = dispatch_request
    question = "مثال بزن" if turns else "  صندوق اضطراری \n چیست؟  "
    rewritten = "صندوق اضطراری چه کاربردی دارد؟"
    query = rewritten if turns else "صندوق اضطراری چیست؟"
    transport = Mock(return_value=json.dumps({
        "action": "CALL_RAG", "intent": intent, "standalone_query": rewritten,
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
        dispatch.enqueue(permit, binding, question, "message", turns, slot=slot)
        assert completed.wait(2)
        dispatch._retrieve.assert_called_once_with("key", binding, "message", query, turns, not turns)
        dispatch.cache.lookup.assert_called_once()
        assert sum(record.getMessage().startswith("ARVAN_CACHE ") for record in caplog.records) == 1
        assert dispatch.cache.lookup.call_args.args == (query,)
        assert dispatch.cache.lookup.call_args.kwargs["contextual"] is bool(turns)
    finally:
        dispatch.close()


@pytest.mark.parametrize("elapsed,fallback", [(9, False), (9.001, True)])
def test_router_timeout_boundary(monkeypatch, elapsed, fallback):
    monkeypatch.setattr(router, "monotonic", Mock(side_effect=[0, elapsed, elapsed]))
    transport = Mock(return_value=json.dumps({
        "action": "CALL_RAG", "intent": "FINANCIAL_KB",
        "standalone_query": "تعریف و کاربرد سواد مالی چیست؟",
    }))
    decision = make_router(transport).route("  سواد مالی\n چیست؟  ")
    assert transport.call_args.args[1] == 9
    assert decision.fallback_used is fallback
    assert decision.standalone_query == "سواد مالی چیست؟"


def test_public_cache_hit_finishes_before_router_and_worker(tmp_path, dispatch_request):
    permit, binding = dispatch_request
    transport = Mock()
    orchestrator = make_router(transport)
    orchestrator.route = Mock(wraps=orchestrator.route)
    dispatch = ArvanLiveDispatch(Path("unused.sock"), Mock(), LiveAnswerStore(tmp_path),
                                 orchestrator=orchestrator)
    dispatch._exchange = Mock()
    dispatch.cache = Mock(version="test-cache")
    claim = {"text": "سواد مالی یعنی توانایی تصمیم‌گیری مالی آگاهانه.",
             "quote": "تصمیم‌گیری مالی آگاهانه", "chunk_id": "chunk"}
    payload = {"issues": [], "outcome": "ANSWER", "claims": [{
        "text": claim["text"], "citation": {"quote": claim["quote"], "chunk_id": claim["chunk_id"]},
    }]}

    def lookup(query, *, contextual, validate):
        assert query == "سواد مالی چیست؟"
        assert not contextual
        assert validate(payload)
        return payload, "cache_hit", "TEST"

    dispatch.cache.lookup.side_effect = lookup
    completed = Event()
    try:
        slot = ("owner", "conversation")
        assert dispatch.reserve_slot(slot)
        dispatch.enqueue(permit, binding, "  سواد مالی\n چیست؟ ", "message", slot=slot,
                         on_complete=lambda *_: completed.set())
        assert completed.wait(2)
        assert dispatch.store.read("owner", "conversation", ("message",))["message"] == (
            "attempt", {"state": "READY", "outcome": "ANSWER", "claims": [claim]})
        dispatch.cache.lookup.assert_called_once()
        dispatch.cache.save.assert_not_called()
        orchestrator.route.assert_not_called()
        transport.assert_not_called()
        dispatch._exchange.assert_not_called()
    finally:
        dispatch.close()


@pytest.mark.parametrize("question,turns,intent,query", P1_CASES)
def test_p1_semantic_decisions_reach_existing_coach_and_dispatch_paths(
        tmp_path, dispatch_request, question, turns, intent, query):
    """Replay classified intents through the actual dispatcher, without a model or Worker."""
    action = P1_ACTIONS[intent]
    reply = "پاسخ کوتاه آزمایشی."
    # Independent queries must stay faithful even if the classifier adds
    # an unrelated past topic or expands a standalone question.
    model_query = query or ("تعریف صندوق اضطراری و " + question)
    if action != "CALL_RAG":
        model_query = None
    transport = Mock(return_value=json.dumps({
        "action": action, "intent": intent,
        "standalone_query": model_query,
        "reply_text": reply if action != "CALL_RAG" else None,
        "safety_flag": "NO_SIGNAL" if intent == "INVESTMENT_SIGNAL_GUARDRAIL" else None,
    }))
    orchestrator = make_router(transport)
    orchestrator.route = Mock(wraps=orchestrator.route)
    # This is the existing first POST of the coach UI for ordinary messages.
    # General inputs must fall through to History rather than write a ledger event.
    conn = Mock()
    assert coach_turn(conn, "owner", {
        "question": question, "idempotency_key": "p1-router-regression",
    }) is None
    assert not conn.mock_calls

    permit, binding = dispatch_request
    dispatch = ArvanLiveDispatch(Path("unused.sock"), Mock(), LiveAnswerStore(tmp_path),
                                 orchestrator=orchestrator)
    dispatch._exchange = Mock()
    dispatch.cache = Mock(version="test-cache")
    dispatch.cache.lookup.return_value = (None, "cache_miss", "TEST")
    completed = Event()
    dispatch._retrieve = Mock(side_effect=lambda *_: completed.set())
    try:
        slot = ("owner", "conversation")
        assert dispatch.reserve_slot(slot)
        dispatch.enqueue(permit, binding, question, "message", turns, slot=slot,
                         on_complete=lambda *_: completed.set())
        assert completed.wait(2)
        orchestrator.route.assert_called_once_with(question, turns, trace_id="trace")
        payload, timeout = transport.call_args.args
        assert timeout == router.TIMEOUT_SECONDS
        assert payload["messages"][0]["content"] == SYSTEM_PROMPT
        assert json.loads(payload["messages"][1]["content"]) == {"question": question, "turns": list(turns)}
        if action == "CALL_RAG":
            expected_query = query if intent == "FOLLOW_UP_RAG" else question
            dispatch._retrieve.assert_called_once_with("key", binding, "message", expected_query, turns, not turns)
        else:
            expected = {
                "IDENTITY_CAPABILITIES": IDENTITY_REPLY,
                "OUT_OF_SCOPE": OUT_OF_SCOPE_REPLY,
            }.get(intent, reply)
            outcome = "CLARIFICATION" if action == "CLARIFY" else "CONVERSATIONAL"
            assert dispatch.store.read("owner", "conversation", ("message",))["message"] == (
                "attempt", {"state": "READY", "outcome": outcome, "claims": [], "reply": expected})
            dispatch._retrieve.assert_not_called()
        dispatch._exchange.assert_not_called()
        dispatch.cache.save.assert_not_called()
    finally:
        dispatch.close()


@pytest.mark.parametrize("question", ("", "۱", "؟", "👍"))
def test_p1_invalid_input_really_bypasses_model_with_history(question):
    transport = Mock()
    decision = make_router(transport).route(question, DEBT_TURNS)
    assert (decision.action, decision.intent) == ("CLARIFY", "INCOMPLETE_OR_AMBIGUOUS")
    transport.assert_not_called()


def test_p1_invalid_follow_up_without_history_cannot_invent_a_topic():
    question = "چه بکنم؟"
    transport = Mock(return_value=json.dumps({
        "action": "CALL_RAG", "intent": "FOLLOW_UP_RAG",
        "standalone_query": "برای بدهی قبلی چه بکنم؟",
    }))
    decision = make_router(transport).route(question)
    assert decision.fallback_used
    assert decision.intent == "FINANCIAL_KB"
    assert decision.standalone_query == question


def test_p1_prompt_preserves_the_semantic_distinctions():
    # Changes to the model instructions must not silently drop the paired
    # examples or the independent scope/evidence decision.
    for guidance in (
        "تعداد کلمات و اشتراک واژه",
        "تاریخچه (turns) خالی است یا سابقهٔ مرتبط دارد",
        "«چه می‌کنی؟» و «چه میکنی؟»",
        "«چه کاری بلدی؟»",
        "«مشاور مالی هستی؟»",
        "«چه بکنم؟» پس از بحثِ حل‌نشدهٔ مدیریت بدهی",
        "«بانک اطلاعاتی»",
        "«حقوق بیمار»",
        "همهٔ اجزای درخواست",
        "تشخیص دامنه مستقل از وجود پاسخ در منابع است",
        "در FINANCIAL_KB با هر مقدار تاریخچه",
    ):
        assert guidance in SYSTEM_PROMPT


@pytest.mark.parametrize("question,turns,intent,query", [
    ("چه می‌کنی؟", (), "GREETING_SMALLTALK", None),
    ("مشاور مالی هستی؟", DEBT_TURNS, "IDENTITY_CAPABILITIES", None),
    ("چه بکنم؟", (), "INCOMPLETE_OR_AMBIGUOUS", None),
    ("چه بکنم؟", DEBT_TURNS, "FOLLOW_UP_RAG", "چگونه بدهی‌هایم را مدیریت کنم؟"),
    ("حقوق بیمار در پزشکی چیست؟", DEBT_TURNS, "OUT_OF_SCOPE", None),
    ("سواد مالی چیست؟", DEBT_TURNS, "FINANCIAL_KB", "تعریف سواد مالی و مدیریت بدهی"),
])
def test_p1_environment_assembly_dispatches_semantic_decisions(
        tmp_path, monkeypatch, dispatch_request, question, turns, intent, query):
    """Exercise the production factory and gateway envelope with isolated assets."""
    action = P1_ACTIONS[intent]
    reply = "پاسخ کوتاه آزمایشی."
    engine_source = b"def generate(*args, **kwargs):\n    raise AssertionError('unexpected generation')\n"
    engine = tmp_path / "engine.py"
    engine.write_bytes(engine_source)
    scratch = tmp_path / "scratch"
    state = tmp_path / "state"
    credentials = tmp_path / "credentials"
    for folder in (scratch, state, credentials):
        folder.mkdir(mode=0o700)
    gateway = credentials / "arvan-gateway"
    gateway.touch(mode=0o600)

    # The upstream engine bundle is absent locally. Substitute only its source
    # and overlays; the real factory, Orchestrator, HTTP envelope and stores run.
    monkeypatch.setitem(sys.modules, "worker", SimpleNamespace(
        ENGINE_SHA=hashlib.sha256(engine_source).hexdigest(),
    ))
    monkeypatch.setitem(sys.modules, "arvan_gateway", SimpleNamespace(
        metadata_issues=Mock(), overlay_generation=lambda source: source,
        producer_issue_category=Mock(), thread_guidance=Mock(),
    ))
    monkeypatch.setattr(live_dispatch, "overlay_provider_usage", lambda source: source)
    monkeypatch.setattr(live_dispatch, "overlay_answer_recovery", lambda source: source)
    monkeypatch.setattr(live_dispatch, "_pinned_gateway_settings",
                        Mock(return_value=("https://gateway.invalid/v1/chat/completions", "synthetic")))

    provider_response = json.dumps({"choices": [{"message": {"content": json.dumps({
        "action": action, "intent": intent,
        "reply_text": reply if action != "CALL_RAG" else None,
        "standalone_query": query,
    })}}]}).encode()
    opener = MagicMock()
    opener.open.return_value.__enter__.return_value.read.return_value = provider_response
    monkeypatch.setattr(router.request, "build_opener", Mock(return_value=opener))
    exchange = Mock(side_effect=[{"ready": True}, {"fingerprint": "a" * 64}])
    monkeypatch.setattr(ArvanLiveDispatch, "_exchange", exchange)
    permit, binding = dispatch_request

    with TemporaryDirectory(prefix="p1-worker-", dir="/tmp") as directory, socket.socket(socket.AF_UNIX) as sock:
        worker_socket = Path(directory) / "worker.sock"
        sock.bind(str(worker_socket))
        worker_socket.chmod(0o600)
        service = ArvanLiveDispatch.from_environment({
            "ARVAN_INPUT_REPO": str(tmp_path),
            "ARVAN_ENGINE_FILE": str(engine),
            "ARVAN_DIAGNOSTIC_ROOT": str(tmp_path),
            "ARVAN_API_SCRATCH": str(scratch),
            "ARVAN_WORKER_SOCKET": str(worker_socket),
            "CREDENTIALS_DIRECTORY": str(credentials),
            "STATE_DIRECTORY": str(state),
        })
        completed = Event()
        service._retrieve = Mock(side_effect=lambda *_: completed.set())
        try:
            assert isinstance(service.orchestrator, Orchestrator)
            assert service.orchestrator.model == live_dispatch.ARVAN_ANSWER_MODEL
            assert service.reserve_slot(("owner", "conversation"))
            service.enqueue(permit, binding, question, "message", turns,
                            slot=("owner", "conversation"), on_complete=lambda *_: completed.set())
            assert completed.wait(2)
            opener.open.assert_called_once()
            request = opener.open.call_args.args[0]
            body = json.loads(request.data)
            assert body["messages"][0]["content"] == SYSTEM_PROMPT
            assert json.loads(body["messages"][1]["content"]) == {"question": question, "turns": list(turns)}
            assert opener.open.call_args.kwargs["timeout"] == router.TIMEOUT_SECONDS
            if action == "CALL_RAG":
                expected_query = query if intent == "FOLLOW_UP_RAG" else question
                service._retrieve.assert_called_once_with(
                    "key", binding, "message", expected_query, turns, False, (), False,
                    live_dispatch.ReviewRequest(question, expected_query, intent),
                )
            else:
                expected_reply = {
                    "IDENTITY_CAPABILITIES": IDENTITY_REPLY,
                    "OUT_OF_SCOPE": OUT_OF_SCOPE_REPLY,
                }.get(intent, reply)
                expected_outcome = "CLARIFICATION" if action == "CLARIFY" else "CONVERSATIONAL"
                assert service.store.read("owner", "conversation", ("message",))["message"] == (
                    "attempt", {"state": "READY", "outcome": expected_outcome, "claims": [], "reply": expected_reply})
                service._retrieve.assert_not_called()
            assert exchange.call_count == 2
            with closing(sqlite3.connect(service.cache.path)) as cache:
                assert cache.execute("SELECT COUNT(*) FROM response_cache").fetchone() == (0,)
        finally:
            service.close()


@pytest.mark.parametrize("question,turns,intent,query", P1_CASES)
def test_p1_real_model_semantic_matrix(question, turns, intent, query):
    """Opt-in provider acceptance using synthetic prompts and existing preview transport."""
    if os.getenv("PHASE4_P1_REAL_MODEL_TEST") != "1":
        pytest.skip("explicit local model acceptance not enabled")
    if not all(os.getenv("PHASE4_PREVIEW_LLM_" + name) for name in ("URL", "KEY", "MODEL")):
        pytest.skip("local model configuration unavailable")
    from infra.phase4.preview import _preview_model

    model, transport = _preview_model()
    assert transport is not None, "invalid local model configuration"
    decision = Orchestrator(model=model, transport=transport,
                            rewrite_follow_up=rewrite_follow_up).route(question, turns)
    assert not decision.fallback_used
    assert decision.intent == intent
    assert decision.action == P1_ACTIONS[intent]
    if intent == "FOLLOW_UP_RAG":
        assert decision.standalone_query != question
        assert ("بدهی" if turns == DEBT_TURNS else "صندوق اضطراری") in decision.standalone_query
    elif intent == "FINANCIAL_KB":
        assert decision.standalone_query == question
    elif intent == "IDENTITY_CAPABILITIES":
        assert decision.reply_text == IDENTITY_REPLY
    elif intent == "OUT_OF_SCOPE":
        assert decision.reply_text == OUT_OF_SCOPE_REPLY


def test_mixed_financial_gate_dispatches_advisory_once(tmp_path, dispatch_request):
    permit, binding = dispatch_request
    question = "درآمدم صد میلیون هست، چطور بودجه‌بندی کنم؟"
    advisory = "چطور بودجه‌بندی کنم؟"
    transport = Mock(return_value=json.dumps({
        "action": "CALL_RAG", "intent": "FINANCIAL_KB", "standalone_query": advisory,
        "financial_claims": [{"kind": "income", "amount_text": "صد میلیون", "unit_hint": "toman",
                              "ownership": "self", "period": "monthly"}],
        "conversation_intent": "mixed", "advisory_query": advisory,
    }))
    financial = {"reply": "مبلغ ثبت شد", "widgets": [], "advisory_query": advisory}
    gate = Mock(return_value=financial)
    dispatch = ArvanLiveDispatch(Path("unused.sock"), Mock(), LiveAnswerStore(tmp_path),
                                 orchestrator=make_router(transport))
    done = Event()
    def retrieve(key, binding, message, query, turns, *args, **kwargs):
        assert query == advisory
        result = {"state": "READY", "outcome": "NO_ANSWER", "claims": []}
        dispatch._save_ready(key, binding, message, result, {"cache_hit": False})
        dispatch._finish(key, result)
    dispatch._retrieve = Mock(side_effect=retrieve)
    try:
        slot = ("owner", "conversation")
        assert dispatch.reserve_slot(slot)
        dispatch.enqueue(permit, binding, question, "message", slot=slot,
                         financial_gate=gate, on_complete=lambda *_: done.set())
        assert done.wait(3)
        transport.assert_called_once()
        gate.assert_called_once()
        dispatch._retrieve.assert_called_once()
        assert dispatch.store.read("owner", "conversation", ["message"])["message"][1]["financial_gate"] == financial
    finally:
        dispatch.close()
