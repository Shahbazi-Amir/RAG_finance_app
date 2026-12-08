from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest

from src.phase3.rag_runtime.arvan_live_dispatch import (
    ArvanLiveDispatch, LiveAnswerStore, public_result, public_terminal_result,
)
from src.phase3.rag_runtime.arvan_turn_policy import DailyQuota, QuotaExceeded, ResponseCache, account_key
from src.phase3.rag_runtime.dispatch_claim_bridge import CommittedDispatchPermit
from src.phase3.rag_runtime.staging_invited_result_fixture import InvitedBinding
from src.phase3.rag_runtime.staging_preflight import AttemptBinding


ANSWER = {"outcome": "ANSWER", "issues": [], "claims": [
    {"text": "سواد مالی", "citation": {"quote": "شاهد مالی", "chunk_id": "fixture"}}
]}


def test_isolated_turns_and_follow_up_rewrite():
    with TemporaryDirectory() as folder:
        store = LiveAnswerStore(Path(folder))
        binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                                 "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
        store.save(binding, "q1", public_result(ANSWER), ANSWER)
        assert store.answered_messages("owner", "chat") == ["q1"]
        assert store.answered_messages("other", "chat") == []
        assert store.answered_messages("owner", "other") == []

        turns = ({"question": "سواد مالی چیست؟", "answer": "سواد مالی"},)
        rewrite = Mock(return_value="سواد مالی چه فایده‌ای دارد؟")
        generate = Mock(return_value=ANSWER)
        service = ArvanLiveDispatch(Path("/unused"), generate, store, rewrite=rewrite)
        service._exchange = Mock(side_effect=lambda req, timeout: {
            "attempt_id": req["attempt_id"], "source": {"question": req["question"]}})
        second = replace(binding, attempt_id="e" * 32)
        permit = CommittedDispatchPermit("owner", AttemptBinding(
            second.attempt_id, second.attempt_request_id, second.attempt_trace_id), uuid4())
        assert service.slots.acquire(blocking=False)
        service.enqueue(permit, second, "خب بیشتر توضیح بده", "q2", turns)
        service.generation.submit(lambda: None).result()
        service.retrieval.shutdown(wait=True)
        service.generation.shutdown(wait=True)
        rewrite.assert_called_once_with("خب بیشتر توضیح بده", turns)
        generate.assert_called_once_with({"question": "سواد مالی چه فایده‌ای دارد؟"}, second.attempt_id, turns)
        assert service.read(second, "q2")["outcome"] == "ANSWER"
        assert not service._shared_query("خب بیشتر توضیح بده", ())
        service.close()


def test_standalone_in_open_thread_writes_and_reuses_shared_cache(tmp_path):
    from threading import Event

    from src.phase3.rag_runtime.arvan_live_dispatch import is_follow_up, rewrite_follow_up, user_live_result

    history = tuple({"question": "سواد مالی چیست؟", "answer": "مدیریت پول"} for _ in range(10))
    for question in ("بیشتر توضیح بده", "همون رو توضیح بده", "یک مثال عملی از همون بزن", "این یعنی چی؟"):
        assert is_follow_up(question)
        assert "سواد مالی" in rewrite_follow_up(question, history)
    assert user_live_result(public_terminal_result("LIVE_REVIEW_REQUIRED")) == {
        "state": "REVIEW_REQUIRED", "outcome": None, "claims": [], "failure": "NO_USABLE_RESPONSE",
    }
    question = "با بدهی چی کار کنم؟"
    assert not is_follow_up(question)
    assert not is_follow_up("برای شغل دوم چه پیشنهادی داری؟؟؟")
    service = ArvanLiveDispatch(tmp_path / "worker", Mock(return_value=ANSWER),
                                LiveAnswerStore(tmp_path), rewrite=Mock())
    service.cache = ResponseCache(tmp_path, 60, "revision")
    service._exchange = Mock(side_effect=lambda req, _: {
        "attempt_id": req["attempt_id"], "source": {"question": req["question"]}})
    binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                             "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
    def enqueue(target, message, turns):
        complete = Event()
        permit = CommittedDispatchPermit("owner", AttemptBinding(
            target.attempt_id, target.attempt_request_id, target.attempt_trace_id), uuid4())
        assert service.slots.acquire(blocking=False)
        service.enqueue(permit, target, question, message, turns, on_complete=lambda *_: complete.set())
        assert complete.wait(5)
    try:
        enqueue(binding, "open-thread", history)
        second = replace(binding, attempt_id="e" * 32, resolved_conversation_id="fresh-chat")
        enqueue(second, "new-thread", ())
        assert service.read(second, "new-thread")["outcome"] == "ANSWER"
        service._exchange.assert_called_once()
        service.generate.assert_called_once_with({"question": question}, binding.attempt_id)
        service.rewrite.assert_not_called()
    finally:
        service.close()


def test_cache_expiry_version_normalization_and_thread_exclusion():
    with TemporaryDirectory() as folder:
        now = [100]
        cache = ResponseCache(Path(folder), 7, "worker-a", clock=lambda: now[0])
        cache.save("سواد مالی چیست؟", ANSWER, contextual=False)
        assert cache.read("  سواد  مالی چیست؟ ", contextual=False) == ANSWER
        assert cache.read("سواد مالی چیست؟", contextual=True) is None
        cache.save("خب بیشتر توضیح بده", ANSWER, contextual=True)
        assert cache.read("خب بیشتر توضیح بده", contextual=False) is None
        for result in ({**ANSWER, "issues": ["REVIEW"]}, {**ANSWER, "outcome": "NO_ANSWER"}):
            cache.save("پرسش دیگر", result, contextual=False)
        assert cache.read("پرسش دیگر", contextual=False) is None
        assert ResponseCache(Path(folder), 7, "worker-b", clock=lambda: now[0]).read(
            "سواد مالی چیست؟", contextual=False) is None
        now[0] += 7
        assert cache.read("سواد مالی چیست؟", contextual=False) is None
        assert cache.path.stat().st_mode & 0o777 == 0o600


def test_quota_replay_persistence_exemption_and_tehran_midnight():
    from apps.api.private_staging_asgi import quota_policy

    def send(i):
        return {"requested_conversation_id": None, "client_message_id": str(i),
                "idempotency_key": "fixture"}
    now = [datetime(2026, 11, 26, 20, 29, 59, tzinfo=timezone.utc).timestamp()]
    vip = account_key("vip@example.invalid")
    policy = lambda: quota_policy({"user_daily_limit_overrides": {"vip@example.invalid": None}})
    with TemporaryDirectory() as folder:
        quota = DailyQuota(Path(folder), policy, clock=lambda: now[0])
        for i in range(100):
            quota.reserve("owner", (), send(i))
            quota.reserve("vip-owner", (vip,), send(i))
        quota.reserve("owner", (), send(0))
        quota.reserve("vip-owner", (vip,), send(100))
        assert quota.read("vip-owner", (vip,)) == {"limit": None, "remaining": None}
        quota = DailyQuota(Path(folder), policy, clock=lambda: now[0])
        with pytest.raises(QuotaExceeded) as denied:
            quota.reserve("owner", (), send(100))
        assert denied.value.quota == {"limit": 100, "remaining": 0}
        assert quota.read("other", ())["remaining"] == 100
        now[0] += 1
        assert quota.read("owner", ())["remaining"] == 100
        assert quota_policy({"default_daily_limit": 20}) == (20, {})
        assert quota.path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("aliases", [("blocked",), ("unlimited", "standard", "blocked")])
def test_zero_quota_override_is_most_restrictive(tmp_path, aliases):
    quota = DailyQuota(tmp_path, lambda: (20, {"blocked": 0, "standard": 3, "unlimited": None}))
    assert quota.read("owner", aliases) == {"limit": 0, "remaining": 0}
    payload = {"requested_conversation_id": None, "client_message_id": "fixture",
               "idempotency_key": "fixture"}
    with pytest.raises(QuotaExceeded) as denied:
        quota.reserve("owner", aliases, payload)
    assert denied.value.quota == {"limit": 0, "remaining": 0}
    assert quota.read("other", ()) == {"limit": 20, "remaining": 20}


def test_live_api_exhaustion_response_is_429_without_retry(monkeypatch):
    from fastapi.testclient import TestClient
    from apps.api import product_session_api as api

    monkeypatch.setenv("API_RUNNER_EXECUTION_MODE", "LIVE_DISPATCH")
    quota = {"limit": 100, "remaining": 0}
    send = Mock(side_effect=QuotaExceeded(quota))
    monkeypatch.setattr(api, "_run_arvan_send", send)
    payload = {"kind": "send_message_request", "contract_version": "product.v1",
               "requested_conversation_id": None, "client_message_id": "question",
               "idempotency_key": "test12345", "question": "سواد مالی چیست؟"}
    response = TestClient(api.app).post("/v1/messages", json=payload)
    assert response.status_code == 429
    assert response.json() == {"code": "DAILY_QUOTA_EXCEEDED", "daily_quota": quota}
    assert response.headers["cache-control"] == "no-store"
    send.assert_called_once()


def test_cache_hit_persists_new_turn_without_retrieval_or_provider(caplog):
    with TemporaryDirectory() as folder:
        path = Path(folder)
        generate = Mock()
        worker = Mock()
        binding = InvitedBinding("second-owner", "a" * 64, 0, 1, None, "new-chat",
                                 "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
        service = ArvanLiveDispatch(path / "unused", generate, LiveAnswerStore(path))
        service._exchange = worker
        service.cache = ResponseCache(path, 604800, "worker-a")
        service.cache.save("سواد مالی چیست؟", ANSWER, contextual=False)
        old = replace(binding, attempt_id="e" * 32)
        held = public_terminal_result("LIVE_REVIEW_REQUIRED")
        service.store.save(old, "old-question", held, {})
        assert service.store.answered_messages("second-owner", "new-chat") == []
        permit = CommittedDispatchPermit("second-owner", AttemptBinding(
            binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
        try:
            assert service.slots.acquire(blocking=False)
            service.enqueue(permit, binding, "سواد مالی چیست؟", "new-question")
            assert service.read(binding, "new-question") == public_result(ANSWER)
            assert service.history("second-owner", "new-chat", ["old-question", "new-question"]) == {
                "old-question": held, "new-question": public_result(ANSWER)}
            assert service.read(binding, "old-question")["state"] == "UNKNOWN"
            assert service.read(old, "missing", terminal_code="LIVE_REVIEW_REQUIRED") == held
            assert json.loads(caplog.records[-1].message.removeprefix("ARVAN_CACHE ")) == {
                "event": "cache_hit", "reason": "VALID_RESULT", "version": "worker-a",
                "intent": "STANDALONE", "memory_turns": 0,
                "request_id": binding.attempt_request_id, "trace_id": binding.attempt_trace_id,
            }
            worker.assert_not_called()
            generate.assert_not_called()
        finally:
            service.close()


@pytest.mark.parametrize("payload", [
    '{"outcome":"ANSWER","issues":["OUTPUT_SCHEMA_INVALID"],"claims":[]}',
    '{"outcome":"ANSWER","issues":[],"claims":[]}',
    '{"outcome":"NO_ANSWER","issues":[],"claims":[]}',
    'null',
    '{malformed JSON',
])
def test_unusable_cached_result_falls_back_to_fresh_validated_retrieval(tmp_path, payload, caplog):
    import sqlite3
    from contextlib import closing

    question = "سواد مالی چیه؟"
    binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                             "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
    service = ArvanLiveDispatch(tmp_path / "unused", Mock(return_value=ANSWER),
                               LiveAnswerStore(tmp_path))
    service.cache = ResponseCache(tmp_path, 60, "worker")
    def retrieve(*args):
        assert service.cache.lookup(question, contextual=False)[1] == "cache_miss"
        return {"attempt_id": binding.attempt_id, "source": {"question": question}}

    service._exchange = Mock(side_effect=retrieve)
    permit = CommittedDispatchPermit("owner", AttemptBinding(
        binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
    try:
        with closing(sqlite3.connect(service.cache.path)) as db, db:
            db.execute("INSERT INTO response_cache (key,expires,payload) VALUES (?,?,?)",
                       (service.cache._key(question), service.cache.clock()+60, payload))
        assert service.reserve_slot("owner")
        service.enqueue(permit, binding, question, "message")
        service.retrieval.shutdown(wait=True)
        service.generation.shutdown(wait=True)
        service._exchange.assert_called_once()
        service.generate.assert_called_once()
        assert service.read(binding, "message") == public_result(ANSWER)
        assert service.cache.read(question, contextual=False) == ANSWER
        event, write = [json.loads(row.message.removeprefix("ARVAN_CACHE ")) for row in caplog.records
                        if row.message.startswith("ARVAN_CACHE ")]
        assert event == {
            "event": "cache_fallback", "reason": "INVALID_CACHED_RESULT", "version": "worker",
            "intent": "STANDALONE", "memory_turns": 0,
            "request_id": binding.attempt_request_id, "trace_id": binding.attempt_trace_id,
        }
        assert write == {"event": "cache_write", "intent": "STANDALONE", "trace_id": binding.attempt_trace_id}
    finally:
        service.close()


@pytest.mark.parametrize("text", [
    "سلام", "سلام چه طوری؟", "سلام چطوری؟", "خوبی؟", "مرسی", "ممنون",
    "تو کی هستی؟ چه کمکی می‌تونی بکنی؟",
])
def test_pure_social_turn_gets_fast_persian_reply(text):
    from src.phase3.rag_runtime.arvan_live_dispatch import conversational_reply

    reply = conversational_reply(text)
    assert reply and "سواد مالی" in reply and "شواهد" not in reply


@pytest.mark.parametrize("text", [
    "سلام، سود مرکب چطور محاسبه می‌شود؟", "ممنون، اگر بدهی دارم چه کنم؟",
    "چه کمکی برای بودجه‌بندی می‌تونی بکنی؟", "خب بیشتر توضیح بده",
])
def test_financial_and_follow_up_turns_remain_grounded(text):
    from src.phase3.rag_runtime.arvan_live_dispatch import conversational_reply

    assert conversational_reply(text) is None


def test_standalone_identity_and_out_of_domain_are_local():
    from src.phase3.rag_runtime.arvan_live_dispatch import IDENTITY_REPLY, conversational_reply

    for text in ("تو چه مدل هوش مصنوعی هستی؟", "اسمت چیه؟", "تو کی هستی؟", "مدلت چیه؟"):
        assert conversational_reply(text) == IDENTITY_REPLY
    for text in ("طرز تهیه کیک", "درباره فوتبال برای حرف بزن", "دربارهٔ سینما توضیح بده"):
        assert "پرسش‌های سواد مالی" in conversational_reply(text)
    for text in ("برای شغل دوم چه پیشنهادی داری؟", "سلام، برای شغل دوم چه پیشنهادی داری؟",
                 "هزینه پخت کیک چقدر است؟", "تو کی هستی و سود مرکب چیست؟",
                 "سواد مالی چیه", "با بدهی چکار کنم", "درباره درآمد فوتبال توضیح بده",
                 "درباره فوتبال برای حرف بزن، وام هم توضیح بده", "برای همین موضوع مثال بزن"):
        assert conversational_reply(text) is None


@pytest.mark.parametrize("prompt,expected",[
    ("سلام چه طوری؟","دستیار هوشمند سواد مالی"),
    ("درباره فوتبال برای حرف بزن","پرسش‌های سواد مالی"),
])
def test_social_reply_with_thread_is_durable_and_bypasses_provider_and_cache(prompt,expected):
    with TemporaryDirectory() as folder:
        path = Path(folder)
        binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                                 "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
        store = LiveAnswerStore(path)
        service = ArvanLiveDispatch(path / "worker", Mock(), store, rewrite=Mock())
        service._exchange = Mock()
        service.cache = Mock()
        permit = CommittedDispatchPermit("owner", AttemptBinding(
            binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
        try:
            assert service.slots.acquire(blocking=False)
            service.enqueue(permit, binding, prompt, "msg", ({"question": "مالی"},))
            result = service.read(binding, "msg")
            assert result["outcome"] == "CONVERSATIONAL"
            assert result["claims"] == []
            assert expected in result["reply"]
            assert store.read("owner", "chat", ["msg"])["msg"][1] == result
            assert store.answered_messages("owner", "chat") == []
            assert service.cache.mock_calls == []
            service.generate.assert_not_called()
            service.rewrite.assert_not_called()
            service._exchange.assert_not_called()
        finally:
            service.close()


@pytest.mark.parametrize("prompt", [
    "برای شغل دوم چه پیشنهادی داری",
    "سواد مالی چیه",
    "با بدهی چکار کنم",
])
def test_financial_examples_enter_the_retrieval_path(tmp_path,prompt):
    service = ArvanLiveDispatch(tmp_path / "worker", Mock(), LiveAnswerStore(tmp_path))
    binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                             "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
    permit = CommittedDispatchPermit("owner", AttemptBinding(
        binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
    try:
        with patch.object(service,"_schedule_retrieval") as retrieval:
            service.enqueue(permit,binding,prompt,"msg")
            retrieval.assert_called_once_with(binding.digest(),binding,"msg",prompt,())
    finally:
        service.close()


def test_live_dispatch_signals_timeout_completion_once(tmp_path):
    service = ArvanLiveDispatch(tmp_path / "unused", Mock(), LiveAnswerStore(tmp_path))
    service._exchange = Mock(side_effect=TimeoutError)
    binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                             "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
    permit = CommittedDispatchPermit("owner", AttemptBinding(
        binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
    callback = Mock()
    try:
        assert service.slots.acquire(blocking=False)
        service.enqueue(permit, binding, "پرسش مالی", "message", on_complete=callback)
        service.retrieval.shutdown(wait=True)
        callback.assert_called_once_with(
            {"state": "UNKNOWN", "outcome": None, "claims": [], "failure": "TIMEOUT"}, "LIVE_TIMEOUT")
        service.generate.assert_not_called()
        assert service.completions == {}
    finally:
        service.close()


@pytest.mark.parametrize("question", [
    "تو چه نوع هوش مصنوعی هستی و در چه زمینه‌هایی می‌تونی کمک کنی؟",
    "چه نوع سوالی بپرسم که جواب بدی؟",
    "دیگه در چه حوزه‌هایی می‌تونم سوال بپرسم؟",
])
def test_conversational_help_stays_local(question):
    from src.phase3.rag_runtime.arvan_live_dispatch import conversational_reply

    from src.phase3.rag_runtime.product_manifesto import TOPICS
    reply = conversational_reply(question)
    assert all(topic in reply for topic in TOPICS)
    assert conversational_reply(question + " و وام چیست؟") is None


def test_live_projection_trims_only_display_padding():
    from src.phase3.rag_runtime.dispatch_claim_bridge import DispatchClaimDenied

    citation = {"quote": " شاهد دقیق ", "chunk_id": "fixture"}
    padded = {**ANSWER, "claims": [{"text": " " + "ا" * 2000 + "\n", "citation": citation}]}
    result = public_result(padded)
    assert result["claims"] == [{"text": "ا" * 2000, **citation}]
    assert public_result({**padded, "issues": ["RETURNED_MODEL_REVIEW"]})["state"] == "REVIEW_REQUIRED"
    with pytest.raises(DispatchClaimDenied):
        public_result({**padded, "claims": [{"text": " ", "citation": citation}]})


def test_attempt_telemetry_survives_reopen_without_payload(tmp_path):
    import sqlite3
    from contextlib import closing
    from src.phase3.rag_runtime.attempt_telemetry import AttemptTelemetry

    service = ArvanLiveDispatch(tmp_path / "unused", Mock(return_value=ANSWER), LiveAnswerStore(tmp_path))
    service.telemetry = AttemptTelemetry(tmp_path)
    service._exchange = Mock(side_effect=lambda request, timeout: {
        "attempt_id": request["attempt_id"], "source": {"question": request["question"]}})
    binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                             "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
    permit = CommittedDispatchPermit("owner", AttemptBinding(
        binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
    try:
        service.record_busy("fixture-admission")
        assert service.slots.acquire(blocking=False)
        service.enqueue(permit, binding, "پرسش خصوصی آزمایشی", "message")
        service.retrieval.shutdown(wait=True)
        service.generation.shutdown(wait=True)
        reopened = AttemptTelemetry(tmp_path)
        with closing(sqlite3.connect(reopened.path)) as db:
            timings = db.execute(
                "SELECT outcome,queue_ms,retrieval_ms,generation_ms,contract_gate_ms,save_ms "
                "FROM telemetry WHERE correlation=?", (binding.attempt_id,)).fetchone()
            assert timings[0] == "ANSWER"
            assert all(type(ms) is int and ms >= 0 for ms in timings[1:])
            assert db.execute("SELECT kind,outcome FROM telemetry WHERE correlation=?",
                              ("fixture-admission",)).fetchone() == ("admission", "ENGINE_BUSY")
        assert "پرسش خصوصی آزمایشی".encode() not in reopened.path.read_bytes()
    finally:
        service.close()


def test_live_admission_limits_each_owner_and_preserves_total_capacity(tmp_path):
    service = ArvanLiveDispatch(tmp_path / "unused", Mock())
    try:
        assert service.reserve_slot("first")
        assert not service.reserve_slot("first")
        for owner in ("second", "third", "fourth"):
            assert service.reserve_slot(owner)
        assert not service.reserve_slot("fifth")
        service.release_slot("second")
        assert service.reserve_slot("fifth")
        assert not service.reserve_slot("first")
    finally:
        service.close()


def test_expired_retrieval_queue_does_not_dispatch_and_releases_owner(tmp_path, monkeypatch):
    from threading import Event

    from src.phase3.rag_runtime import arvan_live_dispatch

    monkeypatch.setattr(arvan_live_dispatch, "QUEUE_WAIT_SECONDS", 0.05)
    service = ArvanLiveDispatch(tmp_path / "unused", Mock())
    service._exchange = Mock()
    unblock = Event()
    expired = Event()
    callback = Mock(side_effect=lambda *_: expired.set())
    binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                             "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
    permit = CommittedDispatchPermit("owner", AttemptBinding(
        binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
    blocker = service.retrieval.submit(unblock.wait)
    try:
        assert service.reserve_slot("owner")
        service.enqueue(permit, binding, "پرسش مالی", on_complete=callback)
        assert expired.wait(5)
        callback.assert_called_once_with(
            {"state": "UNKNOWN", "outcome": None, "claims": [], "failure": "TIMEOUT"}, "LIVE_QUEUE_TIMEOUT")
    finally:
        unblock.set()
        blocker.result(timeout=5)
        service.retrieval.shutdown(wait=True)
        service.close()
    service._exchange.assert_not_called()
    assert not service.active_owners


@pytest.mark.parametrize("wrapped_reason,expected,kind", [
    (TimeoutError(), "LIVE_TIMEOUT", "TimeoutError"),
    (OSError(), "LIVE_PROVIDER_ERROR", "OSError"),
])
def test_generation_classifies_provider_transport_failure(tmp_path, wrapped_reason, expected, kind):
    from urllib.error import URLError

    service = ArvanLiveDispatch(tmp_path / "unused", Mock(side_effect=URLError(wrapped_reason)))
    service._finish = Mock()
    service._deadline = Mock(return_value=float("inf"))
    binding = Mock(attempt_id="attempt")
    try:
        service._generate("key", binding, None, {}, (), False)
        service._finish.assert_called_once_with(
            "key", {"state": "UNKNOWN", "outcome": None, "claims": []}, reason=expected,
            error_kind=kind, provider_http_status=None)
    finally:
        service.close()


def test_contract_review_telemetry_stores_only_allowlisted_reason(tmp_path, caplog):
    import sqlite3
    from contextlib import closing

    from src.phase3.rag_runtime.attempt_telemetry import AttemptTelemetry

    service = ArvanLiveDispatch(tmp_path / "unused", Mock())
    service.telemetry = AttemptTelemetry(tmp_path)
    binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                             "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
    permit = CommittedDispatchPermit("owner", AttemptBinding(
        binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
    service._exchange = Mock(return_value={
        "attempt_id": binding.attempt_id, "source": {"question": "پرسش مالی"}})
    service.generate.return_value = {
        **ANSWER, "issues": ["untrusted-provider-data", "RETURNED_MODEL_REVIEW"]}
    try:
        assert service.reserve_slot("owner")
        service.enqueue(permit, binding, "پرسش مالی")
        service.retrieval.shutdown(wait=True)
        service.generation.shutdown(wait=True)
        assert service.read(binding)["state"] == "REVIEW_REQUIRED"
        with closing(sqlite3.connect(service.telemetry.path)) as db:
            assert db.execute("SELECT outcome,review_reason FROM telemetry").fetchone() == (
                "CONTRACT_GATE_HELD", "RETURNED_MODEL_REVIEW")
        assert b"untrusted-provider-data" not in service.telemetry.path.read_bytes()
        event = next(json.loads(record.message.split(" ", 1)[1]) for record in caplog.records
                     if record.message.startswith("ARVAN_ANSWER_REVIEW "))
        assert event["code"] == "UNUSABLE_RESPONSE"
        assert event["stage"] == "provider_output"
        assert event["reason"] == "RETURNED_MODEL_REVIEW"
    finally:
        service.close()

def test_generation_error_telemetry_stores_only_error_class_and_status(tmp_path):
    import sqlite3
    from contextlib import closing
    from urllib.error import HTTPError

    from src.phase3.rag_runtime.attempt_telemetry import AttemptTelemetry

    service = ArvanLiveDispatch(tmp_path / "unused", Mock(side_effect=HTTPError(
        "https://unused.invalid", 504, "private-provider-detail", None, None)))
    service.telemetry = AttemptTelemetry(tmp_path)
    binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                             "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
    permit = CommittedDispatchPermit("owner", AttemptBinding(
        binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
    service._exchange = Mock(return_value={
        "attempt_id": binding.attempt_id, "source": {"question": "پرسش مالی"}})
    try:
        assert service.reserve_slot("owner")
        service.enqueue(permit, binding, "پرسش مالی")
        service.retrieval.shutdown(wait=True)
        service.generation.shutdown(wait=True)
        with closing(sqlite3.connect(service.telemetry.path)) as db:
            assert db.execute("SELECT outcome,error_kind,provider_http_status FROM telemetry").fetchone() == (
                "LIVE_PROVIDER_ERROR", "HTTPError", 504)
        assert b"private-provider-detail" not in service.telemetry.path.read_bytes()
    finally:
        service.close()


def test_scope_router_fast_reply_and_fail_safe_to_rag(tmp_path):
    from threading import Event
    from src.phase3.rag_runtime.answer_presentation import ANSWER_SYSTEM_PROMPT
    from src.phase3.rag_runtime.arvan_live_dispatch import _parse_scope_route

    prompt = " ".join(ANSWER_SYSTEM_PROMPT.split())
    assert "مشاور مالی حرفه‌ای، آموزش‌دیده" in prompt
    assert "بازصورت‌بندی کن" in prompt and "فرایند فکر" in prompt
    assert "یک نقل‌قول پیوسته و بدون تغییر از همان قطعه" in prompt and "NO_ANSWER" in prompt
    assert _parse_scope_route('{"route":"OUT_OF_SCOPE"}') == "OUT_OF_SCOPE"
    assert _parse_scope_route('```json\n{"route":"GREETING"}\n```') == "FINANCIAL"
    assert _parse_scope_route('{"route":"GREETING","route":"IDENTITY"}') == "FINANCIAL"
    assert _parse_scope_route("not json") == "FINANCIAL"

    router = Mock(side_effect=["OUT_OF_SCOPE", RuntimeError("router timeout")])
    generate = Mock(return_value=ANSWER)
    worker = Mock(side_effect=lambda req, _: {
        "attempt_id": req["attempt_id"], "source": {"question": req["question"]}})
    service = ArvanLiveDispatch(tmp_path / "worker", generate, LiveAnswerStore(tmp_path), scope_router=router)
    service._exchange = worker
    binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                             "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
    try:
        done1 = Event()
        permit1 = CommittedDispatchPermit("owner", AttemptBinding(
            binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
        assert service.reserve_slot("owner")
        service.enqueue(permit1, binding, "درباره تاریخ ژاپن اطلاعات بده", "m1", on_complete=lambda *_: done1.set())
        assert done1.wait(5)
        res1 = service.read(binding, "m1")
        assert res1["outcome"] == "CONVERSATIONAL"
        assert "پرسش‌های سواد مالی" in res1["reply"]
        worker.assert_not_called()
        generate.assert_not_called()

        done2 = Event()
        b2 = replace(binding, attempt_id="e" * 32)
        permit2 = CommittedDispatchPermit("owner", AttemptBinding(
            b2.attempt_id, b2.attempt_request_id, b2.attempt_trace_id), uuid4())
        assert service.reserve_slot("owner")
        service.enqueue(permit2, b2, "لطفاً این مسئله را شرح بده", "m2", on_complete=lambda *_: done2.set())
        assert done2.wait(5)
        assert service.read(b2, "m2")["outcome"] == "ANSWER"
        worker.assert_called_once()
        generate.assert_called_once()
        for attempt, turns in (
            ("f", ()),
            ("1", ({"question": "بودجه چیست؟", "answer": "برنامهٔ خرج و درآمد"},)),
        ):
            done = Event()
            local = replace(binding, attempt_id=attempt * 32)
            permit = CommittedDispatchPermit("owner", AttemptBinding(
                local.attempt_id, local.attempt_request_id, local.attempt_trace_id), uuid4())
            assert service.reserve_slot("owner")
            service.enqueue(permit, local, "رییس جمهور ایران کیه؟", attempt, turns,
                            on_complete=lambda *_: done.set())
            assert done.wait(5)
            assert service.read(local, attempt)["outcome"] == "CONVERSATIONAL"
        worker.assert_called_once()
        assert router.call_count == 2
    finally:
        service.close()


@pytest.mark.parametrize("question", ["یک", "چه طروی؟"])
def test_fragments_and_misspelled_chitchat_skip_retrieval(question):
    from src.phase3.rag_runtime.arvan_live_dispatch import conversational_reply

    assert "سواد مالی" in conversational_reply(question)


def test_stop_releases_only_the_cancelled_chat_slot(tmp_path):
    service = ArvanLiveDispatch(tmp_path / "unused", Mock())
    service._schedule_retrieval = Mock()
    first = ("owner", "chat")
    other = ("owner", "other-chat")
    binding = InvitedBinding("owner", "a" * 64, 0, 1, None, "chat",
                             "client", "key12345", "b" * 32, "c" * 32, "d" * 32)
    permit = CommittedDispatchPermit("owner", AttemptBinding(
        binding.attempt_id, binding.attempt_request_id, binding.attempt_trace_id), uuid4())
    completion = Mock()
    try:
        assert service.reserve_slot(first)
        service.enqueue(permit, binding, "پرسش مالی", slot=first, on_complete=completion)
        assert not service.reserve_slot(first)
        assert service.reserve_slot(other)
        service.cancel(binding)
        assert service.reserve_slot(first)
        assert not service.reserve_slot(other)
        service._finish(binding.digest(), service._result("UNKNOWN"))
        assert not service.reserve_slot(first)
        completion.assert_not_called()
    finally:
        service.release_slot(first)
        service.release_slot(other)
        service.close()


def test_non_rag_intents_have_distinct_guidance_and_keep_financial_definition_grounded():
    from src.phase3.rag_runtime.arvan_live_dispatch import conversational_reply

    replies = [conversational_reply(text) for text in
               ("سلام", "چه طروی؟", "من می‌خوام", "این دستیار هوشمند سواد مالی چیست؟", "پایتخت ژاپن کجاست؟")]
    assert all(replies) and len(set(replies)) == 5
    assert "دستیار هوشمند سواد مالی" in replies[3]
    assert conversational_reply("سواد مالی چیست؟") is None
