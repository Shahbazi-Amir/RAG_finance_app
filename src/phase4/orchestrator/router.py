"""Bounded model routing with a deterministic retrieval fallback."""

from dataclasses import replace
from contextvars import ContextVar
import json
import logging
import re
from time import monotonic
from urllib import request
from unicodedata import normalize

from src.phase4.billing.meter import metered_call
from src.phase4.billing.service import PlanQuotaExceeded

from .prompts import IDENTITY_REPLY, OUT_OF_SCOPE_REPLY, SYSTEM_PROMPT
from .retrieval_plan import parse_retrieval_queries
from .schemas import ALLOWED_ACTIONS, CHAT_VIEWS, INTENT_ACTIONS, MEMAR_CARDS, OrchestratorDecision

TIMEOUT_SECONDS = 9
MAX_RESPONSE_BYTES = 16384
logger = logging.getLogger(__name__)
_card_choice = ContextVar("memar_card_choice", default=None)
_card_listener = ContextVar("memar_card_listener", default=None)


def is_hypothetical(question):
    """Keep explicitly conditional and third-person scenarios outside private tools."""
    text = normalize("NFKC", question).translate(str.maketrans({"ك": "ک", "ي": "ی", "ى": "ی", "‌": " "}))
    text = re.sub(r"[َُِّْٔ]", "", text)
    return bool(re.search(r"(?<!\w)(?:اگر|گر|فرض کن(?:ید)?|به فرض)(?!\w)", text)
                or re.search(r"(?<!\w)(?:کسی|فردی|شخصی)(?!\w)", text))


def listen_for_memar_card(question, callback):
    """Connect the existing presentation loader with the model's decision in this worker."""
    decision = _card_choice.get()
    _card_choice.set(None)
    _card_listener.set(None)
    if decision is not None and decision[0] is question:
        if decision[1]:
            callback(decision[1])
    else:
        _card_listener.set((question, callback))


def _publish_card_choice(question, card):
    listener = _card_listener.get()
    _card_listener.set(None)
    _card_choice.set(None)
    if listener is not None and listener[0] is question:
        if card:
            listener[1](card)
    else:
        _card_choice.set((question, card))



def gateway_transport(endpoint, secret, stage="router"):
    class NoRedirect(request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    opener = request.build_opener(request.ProxyHandler({}), NoRedirect())

    def send(payload, timeout):
        req = request.Request(
            endpoint, data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": "apikey " + secret, "Content-Type": "application/json"},
            method="POST",
        )
        def receive():
            with opener.open(req, timeout=timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                return {"invalid_response_bytes": len(raw)}
            try:
                return json.loads(raw)
            except ValueError:
                return {"invalid_response": raw.decode("utf-8", errors="replace")}
        return metered_call(stage, payload, receive)["choices"][0]["message"]["content"]

    return send


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("ROUTER_DUPLICATE_FIELD")
    return fields


def _parse(content, turns, extra_tools=(), question=None):
    content = content.strip()
    fenced = re.fullmatch(r"```json[ \t]*\r?\n(.*?)\r?\n```", content, re.DOTALL)
    doc = json.loads(fenced[1] if fenced else content, object_pairs_hook=_unique_fields)
    if not isinstance(doc, dict) or doc.keys() - {
        "action", "intent", "reply_text", "standalone_query", "safety_flag", "memar_card",
        "retrieval_queries", "financial_claims", "conversation_intent", "advisory_query", "qualitative_facts", "requested_views",
    }:
        raise ValueError("ROUTER_INVALID_FIELDS")
    action, intent = doc["action"], doc["intent"]
    views = doc.get("requested_views")
    if views is None:
        views = []
    if (not isinstance(views, list) or len(views) > len(CHAT_VIEWS)
            or any(not isinstance(view, str) or view not in CHAT_VIEWS for view in views)
            or len(set(views)) != len(views)):
        raise ValueError("ROUTER_INVALID_VIEWS")
    if question and is_hypothetical(question) or intent not in {"COACH_VIEW", "FINANCIAL_KB", "FOLLOW_UP_RAG"}:
        views = []
    if intent == "COACH_VIEW" and not views:
        raise ValueError("ROUTER_MISSING_VIEW")
    if action not in ALLOWED_ACTIONS or action not in INTENT_ACTIONS.get(intent, ()):
        raise ValueError("ROUTER_INVALID_DECISION")
    if intent == "FOLLOW_UP_RAG" and not turns:
        raise ValueError("ROUTER_MISSING_HISTORY")
    reply, query, flag = (doc.get(field) for field in ("reply_text", "standalone_query", "safety_flag"))
    if action == "CALL_RAG":
        if (reply is not None or not isinstance(query, str) or not 4 <= len(query) <= 500
                or len(query.splitlines()) != 1 or not 4 <= len(query.strip())):
            raise ValueError("ROUTER_INVALID_QUERY")
    elif query is not None or not isinstance(reply, str) or not reply.strip() or len(reply) > 600:
        raise ValueError("ROUTER_INVALID_REPLY")
    if flag != ("NO_SIGNAL" if intent == "INVESTMENT_SIGNAL_GUARDRAIL" else None):
        raise ValueError("ROUTER_INVALID_SAFETY_FLAG")
    card = doc.get("memar_card")
    if card is not None:
        accepted = isinstance(card, str) and action == "CALL_RAG" and (
            card in MEMAR_CARDS and intent in ("FINANCIAL_KB", "FOLLOW_UP_RAG")
            or card in extra_tools and intent in ("FINANCIAL_KB", "FOLLOW_UP_RAG", "PERSONAL_CALC_NEEDED")
        )
        if not accepted:
            raise ValueError("ROUTER_INVALID_MEMAR_CARD")
    # These replies express the product's identity and scope rather than
    # a factual answer supplied by the routing model.
    if intent == "IDENTITY_CAPABILITIES":
        reply = IDENTITY_REPLY
    elif intent == "OUT_OF_SCOPE":
        reply = OUT_OF_SCOPE_REPLY
    from .understanding import parse_claims
    claims, conversation_intent, advisory = parse_claims(doc, question)
    from .qualitative import parse_facts
    facts = parse_facts(doc, question)
    return OrchestratorDecision(action, intent, reply and reply.strip(), query and query.strip(), flag,
                                financial_claims=claims, conversation_intent=conversation_intent, advisory_query=advisory, qualitative_facts=facts,
                                memar_card=card, requested_views=tuple(views), retrieval_queries=(
                                    parse_retrieval_queries(doc.get("retrieval_queries"))
                                    if action == "CALL_RAG" and intent in {"FINANCIAL_KB", "FOLLOW_UP_RAG"}
                                    else ()
                                ))


class Orchestrator:
    def __init__(self, *, model, transport, rewrite_follow_up, extra_tools=()):
        self.model = model
        self.transport = transport
        self.rewrite_follow_up = rewrite_follow_up
        self.tool_registry = {}
        self.extra_tools = frozenset(extra_tools)

    def _fallback(self, question, turns, trace_id):
        logger.warning("PHASE4_ORCHESTRATOR_FALLBACK %s", json.dumps({"trace_id": trace_id}))
        query = question
        if turns:
            try:
                query = self.rewrite_follow_up(question, turns)
            except Exception:
                # The original question can still be retrieved with private context.
                pass
        query = " ".join(query.split())
        if len(query) < 4:
            query = f"پرسش مالی: {query}"
        from .understanding import DeterministicTurnUnderstandingProvider
        decision = DeterministicTurnUnderstandingProvider().route(question, turns)
        return decision if decision.financial_claims or decision.requested_views else replace(decision, standalone_query=query[:500].rstrip())

    def route(self, question, turns=(), *, trace_id=None):
        started = monotonic()
        if len(question) > 1200:
            decision = self._fallback(question, turns, trace_id)
        elif len(question.strip()) <= 1 or not any(char.isalnum() for char in question):
            decision = OrchestratorDecision(
                "CLARIFY", "INCOMPLETE_OR_AMBIGUOUS",
                reply_text="لطفاً پرسش مالی‌تان را کمی بیشتر توضیح دهید.",
            )
        else:
            try:
                payload = {
                    "model": self.model, "temperature": 0, "max_tokens": 1800,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": json.dumps(
                            {"question": question, "turns": turns}, ensure_ascii=False)},
                    ],
                }
                content = self.transport(payload, TIMEOUT_SECONDS)
                if monotonic() - started > TIMEOUT_SECONDS:
                    raise TimeoutError()
                decision = _parse(content, turns, self.extra_tools, question)
                if decision.intent == "OUT_OF_SCOPE" or not decision.financial_claims:
                    from .understanding import DeterministicTurnUnderstandingProvider
                    fallback = DeterministicTurnUnderstandingProvider().route(question, turns)
                    if fallback.financial_claims:
                        decision = replace(fallback, qualitative_facts=decision.qualitative_facts or fallback.qualitative_facts)
                    elif not decision.requested_views and decision.intent in {"FINANCIAL_KB", "FOLLOW_UP_RAG"} and fallback.requested_views:
                        decision = fallback
                    elif not decision.qualitative_facts and fallback.qualitative_facts:
                        decision = replace(decision, qualitative_facts=fallback.qualitative_facts,
                                           conversation_intent=fallback.conversation_intent, advisory_query=fallback.advisory_query)
            except PlanQuotaExceeded:
                raise
            except Exception:
                decision = self._fallback(question, turns, trace_id)
        if decision.advisory_query and decision.intent != "INVESTMENT_SIGNAL_GUARDRAIL":
            decision = replace(decision, action="CALL_RAG", intent="FINANCIAL_KB", standalone_query=decision.advisory_query,
                               reply_text=None, safety_flag=None, retrieval_queries=())
        if decision.action == "CALL_RAG" and decision.intent == "FINANCIAL_KB" and not decision.advisory_query:
            original_query = " ".join(question.split())
            if 4 <= len(original_query) <= 500:
                decision = replace(decision, standalone_query=original_query)
        if decision.qualitative_facts and decision.conversation_intent == "registration":
            decision = replace(decision, action="CLARIFY", intent="PERSONAL_CALC_NEEDED",
                               standalone_query=None, retrieval_queries=(), memar_card=None,
                               reply_text="اطلاعات را دریافت کردم.")
        elif decision.qualitative_facts and decision.action == "CALL_RAG":
            # Never include the stored personal claims in the public retrieval query.
            advisory = decision.advisory_query or "روش برنامه ریزی مالی برای بودجه و اهداف چیست؟"
            from .qualitative import _text, offline_facts
            if offline_facts(advisory) or any(isinstance(fact.value, str) and _text(fact.value) in _text(advisory)
                   or isinstance(fact.value, dict) and _text(str(fact.value.get('title', ''))) in _text(advisory)
                   for fact in decision.qualitative_facts):
                advisory = "روش برنامه ریزی مالی برای بودجه و اهداف چیست؟"
            decision = replace(decision, standalone_query=advisory, advisory_query=advisory,
                               conversation_intent="mixed", retrieval_queries=())
        decision = replace(decision, latency_ms=int((monotonic() - started) * 1000))
        logger.info("PHASE4_ORCHESTRATOR_DECISION %s", json.dumps({
            "trace_id": trace_id, "action": decision.action, "intent": decision.intent,
            "latency_ms": decision.latency_ms, "fallback_used": decision.fallback_used,
            "memory_turns": len(turns),
        }))
        _publish_card_choice(question, decision.memar_card if decision.memar_card in MEMAR_CARDS else None)
        return decision
