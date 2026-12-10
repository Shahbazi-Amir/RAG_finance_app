"""Bounded model routing with a deterministic retrieval fallback."""

from dataclasses import replace
import json
import logging
import re
from time import monotonic
from urllib import request

from .prompts import SYSTEM_PROMPT
from .schemas import ALLOWED_ACTIONS, INTENT_ACTIONS, OrchestratorDecision

TIMEOUT_SECONDS = 9
MAX_RESPONSE_BYTES = 16384
logger = logging.getLogger(__name__)


def gateway_transport(endpoint, secret):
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
        with opener.open(req, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("ROUTER_RESPONSE_TOO_LARGE")
        return json.loads(raw)["choices"][0]["message"]["content"]

    return send


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("ROUTER_DUPLICATE_FIELD")
    return fields


def _parse(content, turns):
    content = content.strip()
    fenced = re.fullmatch(r"```json[ \t]*\r?\n(.*?)\r?\n```", content, re.DOTALL)
    doc = json.loads(fenced[1] if fenced else content, object_pairs_hook=_unique_fields)
    if not isinstance(doc, dict) or doc.keys() - {
        "action", "intent", "reply_text", "standalone_query", "safety_flag",
    }:
        raise ValueError("ROUTER_INVALID_FIELDS")
    action, intent = doc["action"], doc["intent"]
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
    return OrchestratorDecision(action, intent, reply and reply.strip(), query and query.strip(), flag)


class Orchestrator:
    def __init__(self, *, model, transport, rewrite_follow_up):
        self.model = model
        self.transport = transport
        self.rewrite_follow_up = rewrite_follow_up
        self.tool_registry = {}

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
        return OrchestratorDecision(
            "CALL_RAG", "FOLLOW_UP_RAG" if turns else "FINANCIAL_KB",
            standalone_query=query[:500].rstrip(), fallback_used=True,
        )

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
                    "model": self.model, "temperature": 0, "max_tokens": 240,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": json.dumps(
                            {"question": question, "turns": turns}, ensure_ascii=False)},
                    ],
                }
                content = self.transport(payload, TIMEOUT_SECONDS)
                if monotonic() - started > TIMEOUT_SECONDS:
                    raise TimeoutError()
                decision = _parse(content, turns)
            except Exception:
                decision = self._fallback(question, turns, trace_id)
        if decision.action == "CALL_RAG" and decision.intent == "FINANCIAL_KB" and not turns:
            original_query = " ".join(question.split())
            if 4 <= len(original_query) <= 500:
                decision = replace(decision, standalone_query=original_query)
        decision = replace(decision, latency_ms=int((monotonic() - started) * 1000))
        logger.info("PHASE4_ORCHESTRATOR_DECISION %s", json.dumps({
            "trace_id": trace_id, "action": decision.action, "intent": decision.intent,
            "latency_ms": decision.latency_ms, "fallback_used": decision.fallback_used,
            "memory_turns": len(turns),
        }))
        return decision
