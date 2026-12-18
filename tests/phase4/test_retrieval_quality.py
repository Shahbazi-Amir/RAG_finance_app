import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.phase3.rag_runtime.arvan_live_dispatch import (
    ArvanLiveDispatch, CommittedDispatchPermit, LiveAnswerStore,
)
from src.phase3.rag_runtime.arvan_turn_policy import ResponseCache
from src.phase4.orchestrator.retrieval_quality import (
    ReviewRequest, generate_with_relevance, semantic_key,
)
from src.phase4.orchestrator.router import Orchestrator


COLLOQUIAL = "سواد مالی چیه؟"
FORMAL = "سواد مالی چه چیزی است؟"
WITNESS = "سواد مالی توانایی درک و به‌کارگیری مفاهیم مالی است."


def answer(chunk_id="definition", quote=WITNESS):
    return {"outcome": "ANSWER", "issues": [], "answer_markdown": quote, "claims": [
        {"text": quote, "citation": {"chunk_id": chunk_id, "quote": quote}},
    ]}


def judge(decision="RELEVANT", ranks=(1,)):
    return json.dumps({"decision": decision, "ranks": list(ranks)})


@pytest.fixture
def dispatch(tmp_path):
    def route(payload, _timeout):
        question = json.loads(payload["messages"][1]["content"])["question"]
        return json.dumps({"action": "CALL_RAG", "intent": "FINANCIAL_KB",
                           "standalone_query": question})

    router = Orchestrator(model="fixture", transport=Mock(side_effect=route), rewrite_follow_up=Mock())
    reviewer = Mock(return_value=judge())
    provider = Mock(return_value=answer())
    worker = Mock(side_effect=lambda request, _timeout: {
        "attempt_id": request["attempt_id"],
        "source": {"question": request["question"], "top10": [{"chunk_id": "definition"}],
                   "context": "[1] " + WITNESS},
    })

    def generate(source, _attempt, _turns=(), *, review):
        def native(timeout, repair, check_context, remaining):
            context = check_context(source["context"])
            assert 0 < remaining() <= timeout
            return provider(context)

        return generate_with_relevance(native, lambda call: call(12, False), review=review,
                                       source=source, transport=reviewer, model="fixture")

    store = LiveAnswerStore(tmp_path)
    service = ArvanLiveDispatch(Path("unused.sock"), generate, store, orchestrator=router)
    service._exchange = worker
    service.relevance_enabled = True
    service.cache = ResponseCache(tmp_path, 15, "gated:exact")
    clock = [1000]
    service.semantic_cache = ResponseCache(tmp_path, 15, "gated:semantic", clock=lambda: clock[0])
    try:
        yield SimpleNamespace(service=service, reviewer=reviewer, provider=provider, worker=worker,
                              router=router, clock=clock)
    finally:
        service.close()


def turn(fixture, question, *, number=1, turns=(), context_loader=None):
    service = fixture.service
    key = f"attempt-{number}"
    owner = f"owner-{number}"
    binding = SimpleNamespace(
        attempt_id=key, attempt_request_id="request", attempt_trace_id="trace",
        owner_user_id=owner, resolved_conversation_id="conversation", digest=lambda: key,
    )
    permit = Mock(spec=CommittedDispatchPermit)
    permit.binding = SimpleNamespace(engine_request_id=key, product_request_id="request", trace_id="trace")
    permit.owner_id = owner
    done = Event()
    slot = (owner, "conversation")
    assert service.reserve_slot(slot)
    service.enqueue(permit, binding, question, "message", turns, slot=slot,
                    on_complete=lambda *_: done.set(), context_loader=context_loader)
    assert done.wait(3)
    return service.read(binding, "message")


def test_equivalent_definitions_hit_same_semantic_cache_without_worker_or_generation(dispatch):
    initial = turn(dispatch, COLLOQUIAL)
    second = turn(dispatch, FORMAL, number=2)
    assert initial == second and initial["outcome"] == "ANSWER"
    assert dispatch.worker.call_count == dispatch.reviewer.call_count == dispatch.provider.call_count == 1
    assert dispatch.router.transport.call_count == 2
    exact = dispatch.service.cache
    assert exact.read(COLLOQUIAL, contextual=False) is not None
    assert exact.read(FORMAL, contextual=False) is None
    canonical = semantic_key(COLLOQUIAL, COLLOQUIAL, (), "FINANCIAL_KB", contextual=False)
    assert exact.read(canonical, contextual=False) is None
    assert dispatch.service.semantic_cache.read(canonical, contextual=False) is not None


def test_history_and_private_summary_isolate_both_cache_paths(dispatch):
    assert turn(dispatch, COLLOQUIAL)["outcome"] == "ANSWER"
    for number, topic in [(2, "بدهی"), (3, "بودجه")]:
        contextual_quote = f"پاسخ جداگانه دربارهٔ {topic} بر پایهٔ شاهد این نوبت است."
        dispatch.provider.return_value = answer(quote=contextual_quote)
        result = turn(dispatch, COLLOQUIAL, number=number, turns=(
            {"question": f"تعریف {topic}", "answer": "پاسخ زمینهٔ آزمایشی"},
        ))
        assert result["claims"][0]["quote"] == contextual_quote
    result = turn(dispatch, FORMAL, number=4, context_loader=lambda _: "خلاصهٔ خصوصی آزمایشی")
    assert result["outcome"] == "ANSWER"
    assert dispatch.worker.call_count == 4
    assert turn(dispatch, FORMAL, number=5)["claims"][0]["quote"] == WITNESS
    assert dispatch.worker.call_count == 4


def test_semantic_expiration_retains_exact_cache(dispatch):
    turn(dispatch, COLLOQUIAL)
    dispatch.clock[0] += 16
    assert turn(dispatch, COLLOQUIAL, number=2)["outcome"] == "ANSWER"
    assert dispatch.worker.call_count == 1
    assert turn(dispatch, FORMAL, number=3)["outcome"] == "ANSWER"
    assert dispatch.worker.call_count == 2


@pytest.mark.parametrize("original,standalone,variants,intent", [
    ("سواد مالی چگونه آموزش داده می‌شود؟", FORMAL, (), "FINANCIAL_KB"),
    ("سواد مالی برای علی چیه؟", FORMAL, (), "FINANCIAL_KB"),
    ("سواد مالی در سال ۱۴۰۵ چیست؟", FORMAL, (), "FINANCIAL_KB"),
    (COLLOQUIAL, FORMAL, (), "FOLLOW_UP_RAG"),
    (COLLOQUIAL, FORMAL, ("تورم چیست؟",), "FINANCIAL_KB"),
    (COLLOQUIAL, FORMAL, (FORMAL, "تورم چیست؟"), "FINANCIAL_KB"),
    (COLLOQUIAL, "تورم چیست؟", (), "FINANCIAL_KB"),
])
def test_semantic_key_rejects_topic_intent_and_qualifier_drift(original, standalone, variants, intent):
    assert semantic_key(original, standalone, variants, intent, contextual=False) is None


def test_canonical_rewrite_preserves_key():
    assert semantic_key(COLLOQUIAL, FORMAL, ("تعریف سواد مالی",), "FINANCIAL_KB", contextual=False) == (
        semantic_key(FORMAL, FORMAL, (), "FINANCIAL_KB", contextual=False))


@pytest.mark.parametrize("question,fragment,verdict,outcome", [
    ("آقای پزشکیان چه گفت؟", "مدیریت بودجهٔ پزشکی و هزینهٔ درمان", "OUT_OF_SCOPE", "CONVERSATIONAL"),
    ("دستور پخت خورش چیه؟", "کاهش هزینه از راه برون‌سپاری تهیهٔ غذا", "OUT_OF_SCOPE", "CONVERSATIONAL"),
    ("چه کار کنم؟", "مدیریت سرمایه با تعیین هدف و بودجه", "AMBIGUOUS", "CLARIFICATION"),
    ("فقر چه اثری بر قدرت خرید دارد؟", "مراحل خرید یکی از کالاهای بادوام", "GAP", "NO_ANSWER"),
])
def test_forced_tangential_pivot_is_stopped_after_retrieval(dispatch, question, fragment, verdict, outcome):
    # The route deliberately misclassifies every case as financial knowledge.
    dispatch.reviewer.return_value = judge(verdict, ())
    dispatch.worker.side_effect = lambda request, _timeout: {
        "attempt_id": request["attempt_id"],
        "source": {"question": request["question"], "top10": [{"chunk_id": "tangent"}], "context": fragment},
    }
    result = turn(dispatch, question)
    assert result["outcome"] == outcome and not result["claims"]
    payload = json.loads(dispatch.reviewer.call_args.args[0]["messages"][1]["content"])
    assert payload["original"] == question and payload["context"] == fragment
    assert payload["chunks_by_rank"] == {"1": "tangent"}
    dispatch.provider.assert_not_called()


def test_valid_quote_from_an_unapproved_chunk_cannot_escape_gate(dispatch):
    source = {"question": COLLOQUIAL, "top10": [{"chunk_id": "definition"}, {"chunk_id": "tangent"}],
              "context": "[1] " + WITNESS + "\n[2] راهنمای آموزش معلمان"}
    dispatch.worker.side_effect = lambda request, _timeout: {
        "attempt_id": request["attempt_id"], "source": {**source, "question": request["question"]},
    }
    dispatch.provider.return_value = answer("tangent", "راهنمای آموزش معلمان")
    assert turn(dispatch, COLLOQUIAL)["outcome"] == "NO_ANSWER"
    assert turn(dispatch, FORMAL, number=2)["outcome"] == "NO_ANSWER"
    assert dispatch.provider.call_count == 2


@pytest.mark.parametrize("bad_response, failure", [
    (judge(ranks=(2,)), "TECHNICAL_ERROR"),
    (judge(ranks=(True,)), "TECHNICAL_ERROR"),
    ('{"decision":"GAP","ranks":[],"decision":"RELEVANT"}', "TECHNICAL_ERROR"),
    (TimeoutError(), "TIMEOUT"),
])
def test_gate_failures_do_not_generate_or_populate_cache(dispatch, bad_response, failure):
    if isinstance(bad_response, Exception):
        dispatch.reviewer.side_effect = bad_response
    else:
        dispatch.reviewer.return_value = bad_response
    assert turn(dispatch, COLLOQUIAL)["failure"] == failure
    dispatch.reviewer.side_effect = None
    dispatch.reviewer.return_value = judge()
    assert turn(dispatch, FORMAL, number=2)["outcome"] == "ANSWER"
    assert dispatch.reviewer.call_count == 2 and dispatch.provider.call_count == 1


def test_relevance_is_checked_once_per_bundle_across_generation_repair():
    reviewer = Mock(return_value=judge())
    source = {"question": FORMAL, "top10": [{"chunk_id": "definition"}]}
    attempts = []

    def native(timeout, repair, check_context, remaining):
        attempts.append(repair)
        assert "definition" in check_context(WITNESS)
        assert remaining() <= timeout
        return answer() if repair else {"issues": ["VERIFIED_SOURCE_MISSING"]}

    def retry(call):
        assert call(12, False)["issues"]
        return call(8, True)

    assert generate_with_relevance(native, retry, review=ReviewRequest(FORMAL, FORMAL, "FINANCIAL_KB"),
                                   source=source, transport=reviewer, model="fixture") == answer()
    assert attempts == [False, True]
    reviewer.assert_called_once()
