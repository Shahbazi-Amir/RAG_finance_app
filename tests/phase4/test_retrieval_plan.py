import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.phase3.rag_runtime.answer_presentation import resolve_text_answer
from src.phase3.rag_runtime.arvan_live_dispatch import (
    ArvanLiveDispatch, CommittedDispatchPermit, LiveAnswerStore,
)
from src.phase4.orchestrator.router import Orchestrator


POVERTY_QUESTION = "تنگدستی چطوری قدرت خریدمونو کم می‌کنه؟"
POVERTY_REWRITE = "فقر چگونه قدرت خرید خانوار را کاهش می‌دهد؟"
POVERTY_QUOTE = "خانوارِ کم‌درآمد توان خرید کالاهای ضروری کمتری دارد."
BUDGET_QUESTION = "بودجه‌بندی خانوار چیست؟"
BUDGET_QUOTE = "بودجه‌بندی یعنی برنامه‌ریزی برای دخل‌وخرج خانوار."
MISS = (None, [], None, ["VERIFIED_SOURCE_MISSING"])


def classified(question, queries, intent="FINANCIAL_KB", action="CALL_RAG"):
    return Orchestrator(model="fixture", rewrite_follow_up=Mock(), transport=Mock(
        return_value=json.dumps({
            "action": action,
            "intent": intent,
            "standalone_query": question if action == "CALL_RAG" else None,
            "reply_text": None if action == "CALL_RAG" else "لطفاً موضوع را روشن کنید.",
            "retrieval_queries": queries,
        })
    ))


def run_turn(tmp_path, question, queries, documents, *, worker_failure=None, turns=(), intent="FINANCIAL_KB",
             standalone=None):
    binding = SimpleNamespace(
        attempt_id="attempt", attempt_request_id="request", attempt_trace_id="trace",
        owner_user_id="owner", resolved_conversation_id="conversation", digest=lambda: "key",
    )
    permit = Mock(spec=CommittedDispatchPermit)
    permit.binding = SimpleNamespace(engine_request_id="attempt", product_request_id="request", trace_id="trace")
    permit.owner_id = "owner"

    def retrieve(payload, timeout):
        assert timeout > 0
        query = payload["question"]
        if query == worker_failure:
            raise TimeoutError()
        rows = documents.get(query, {})
        return {"attempt_id": payload["attempt_id"], "source": {"question": query, "fixture": rows}}

    def generate(source, *_):
        evidence = {
            i: ({"chunk_id": chunk_id, "source_id": "source"}, quote)
            for i, (chunk_id, quote) in enumerate(source["fixture"].items(), 1)
        }
        quote = next(iter(source["fixture"].values()), None)
        parser_input = {
            "outcome": "ANSWER",
            "answer_markdown": f"توضیح منبع دربارهٔ موضوع چنین است «{quote}» [1]" if quote else
                               "این جمله در هیچ‌یک از قطعه‌های بازیابی‌شده یافت نشد.",
            "citations": [],
        }
        outcome, claims, markdown, issues = resolve_text_answer(parser_input, evidence)
        return {"outcome": outcome, "claims": claims, "answer_markdown": markdown, "issues": issues}

    dispatch = ArvanLiveDispatch(Path("unused.sock"), Mock(side_effect=generate), LiveAnswerStore(tmp_path),
                                 orchestrator=classified(standalone or question, queries, intent))
    dispatch._exchange = Mock(side_effect=retrieve)
    dispatch.cache = Mock(version="fixture")
    dispatch.cache.lookup.return_value = (None, "cache_miss", "TEST")
    completed = Event()
    try:
        slot = ("owner", "conversation")
        assert dispatch.reserve_slot(slot)
        dispatch.enqueue(permit, binding, question, "message", turns, slot=slot,
                         on_complete=lambda *_: completed.set())
        assert completed.wait(3)
        result = dispatch.read(binding, "message")
        retrievals = [call.args[0]["question"] for call in dispatch._exchange.call_args_list]
        generations = [call.args[0]["question"] for call in dispatch.generate.call_args_list]
        return result, retrievals, generations, dispatch.cache.save.call_count
    finally:
        dispatch.close()


def test_rewrite_recovers_real_fixture_witness_when_original_misses(tmp_path):
    result, retrievals, generations, writes = run_turn(
        tmp_path, POVERTY_QUESTION, [POVERTY_REWRITE], {POVERTY_REWRITE: {"poverty": POVERTY_QUOTE}})
    assert retrievals == [POVERTY_QUESTION, POVERTY_REWRITE]
    assert generations == [POVERTY_REWRITE]
    assert result["outcome"] == "ANSWER"
    assert result["claims"] == [{"text": POVERTY_QUOTE, "quote": POVERTY_QUOTE, "chunk_id": "poverty"}]
    assert writes == 0


def test_rewrite_falls_back_to_original_when_rewrite_has_no_verified_source(tmp_path):
    result, retrievals, generations, writes = run_turn(
        tmp_path, POVERTY_QUESTION, [POVERTY_REWRITE], {POVERTY_QUESTION: {"poverty": POVERTY_QUOTE}})
    assert retrievals == [POVERTY_QUESTION, POVERTY_REWRITE]
    assert generations == [POVERTY_REWRITE, POVERTY_QUESTION]
    assert result["outcome"] == "ANSWER"
    assert writes == 0


def test_optional_rewrite_timeout_keeps_original_answer(tmp_path):
    result, retrievals, generations, _ = run_turn(
        tmp_path, POVERTY_QUESTION, [POVERTY_REWRITE],
        {POVERTY_QUESTION: {"poverty": POVERTY_QUOTE}}, worker_failure=POVERTY_REWRITE)
    assert retrievals == [POVERTY_QUESTION, POVERTY_REWRITE]
    assert generations == [POVERTY_QUESTION]
    assert result["outcome"] == "ANSWER"


def test_follow_up_rewrites_resolved_topic(tmp_path):
    turns = ({"question": "فقر چیست؟", "answer": "موضوع بحث تنگدستی است."},)
    result, retrievals, generations, writes = run_turn(
        tmp_path, "روی قدرت خرید چه اثری دارد؟", [POVERTY_REWRITE],
        {POVERTY_REWRITE: {"poverty": POVERTY_QUOTE}},
        standalone=POVERTY_QUESTION, intent="FOLLOW_UP_RAG", turns=turns)
    assert retrievals == [POVERTY_QUESTION, POVERTY_REWRITE]
    assert generations == [POVERTY_REWRITE]
    assert result["outcome"] == "ANSWER"
    assert writes == 0


@pytest.mark.parametrize("with_second", [True, False])
def test_decomposition_keeps_disjoint_witnesses_and_marks_missing_part(tmp_path, with_second):
    question = "فقر چطور قدرت خرید را کاهش می‌دهد و بودجه‌بندی خانوار چیست؟"
    documents = {POVERTY_REWRITE: {"poverty": POVERTY_QUOTE}}
    if with_second:
        documents[BUDGET_QUESTION] = {"budget": BUDGET_QUOTE}
    result, retrievals, generations, writes = run_turn(
        tmp_path, question, [POVERTY_REWRITE, BUDGET_QUESTION], documents)
    assert retrievals == generations == [POVERTY_REWRITE, BUDGET_QUESTION]
    assert result["outcome"] == "ANSWER"
    markdown = result["answer_markdown"]
    assert markdown.index("بخش اول") < markdown.index("بخش دوم")
    assert [claim["chunk_id"] for claim in result["claims"]] == (
        ["poverty", "budget"] if with_second else ["poverty"])
    assert (BUDGET_QUOTE in markdown) == with_second
    assert ("شواهد کافی ندارم" in markdown) != with_second
    assert writes == 0


def test_multipart_worker_timeout_is_not_reported_as_missing_evidence(tmp_path):
    result, _, generations, writes = run_turn(
        tmp_path, "تأثیر فقر بر قدرت خرید چیست و بودجه‌بندی چیست؟",
        [POVERTY_REWRITE, BUDGET_QUESTION], {POVERTY_REWRITE: {"poverty": POVERTY_QUOTE}},
        worker_failure=BUDGET_QUESTION)
    assert result["failure"] == "TIMEOUT"
    assert not generations and writes == 0


def test_multipart_without_any_verified_source_abstains(tmp_path):
    result, _, generations, writes = run_turn(
        tmp_path, "تأثیر فقر بر قدرت خرید چیست و بودجه‌بندی چیست؟",
        [POVERTY_REWRITE, BUDGET_QUESTION], {})
    assert result == {"state": "READY", "outcome": "NO_ANSWER", "claims": []}
    assert generations == [POVERTY_REWRITE, BUDGET_QUESTION] and writes == 0


@pytest.mark.parametrize("queries", [
    "string", ["query"] * 3, ["عبارت یکسان", " عبارت   یکسان "], ["چند\nخط"],
    [123], ["الف" * 121],
])
def test_invalid_plan_does_not_change_routing(queries):
    decision = classified(POVERTY_QUESTION, queries).route(POVERTY_QUESTION)
    assert decision.standalone_query == POVERTY_QUESTION
    assert decision.retrieval_queries == ()
    assert not decision.fallback_used


@pytest.mark.parametrize("question,intent,action", [
    ("آقای پزشکیان چه گفت؟", "OUT_OF_SCOPE", "DIRECT_REPLY"),
    ("دستور پخت خورش چیست؟", "OUT_OF_SCOPE", "DIRECT_REPLY"),
    ("چه بکنم؟", "INCOMPLETE_OR_AMBIGUOUS", "CLARIFY"),
])
def test_search_plan_cannot_override_route(question, intent, action):
    decision = classified(question, [BUDGET_QUESTION], intent, action).route(question)
    assert decision.action == action
    assert decision.retrieval_queries == ()


def test_inline_witness_recovers_only_a_verbatim_span():
    evidence = {1: ({"chunk_id": "poverty", "source_id": "source"}, POVERTY_QUOTE)}
    parsed = {"outcome": "ANSWER", "citations": [],
              "answer_markdown": f"منبع چنین توضیح می‌دهد «{POVERTY_QUOTE.replace('کم', 'كم', 1)}» [1]"}
    outcome, claims, _, issues = resolve_text_answer(parsed, evidence)
    assert (outcome, issues) == ("ANSWER", [])
    citation = claims[0]["citation"]
    assert citation["quote"] == POVERTY_QUOTE
    assert POVERTY_QUOTE[citation["start_char_in_context_chunk"]:citation["end_char_in_context_chunk"]] == citation["quote"]

    parsed["answer_markdown"] = parsed["answer_markdown"].replace("کمتری", "بیشتری")
    assert resolve_text_answer(parsed, evidence) == MISS
