"""One routing decision and literal financial extraction, with a deterministic fallback."""
from dataclasses import replace
from typing import Protocol
import re

from src.phase4.calculators.chat_profile import _normalized_command
from src.phase4.calculators.ledger_parser import (
    LedgerEvent, parse_colloquial_amount, parse_financial_declaration, parse_financial_declarations,
)
from .schemas import FinancialClaim, OrchestratorDecision

_FIELDS = {
    "monthly_income": "income", "monthly_expenses": "expense", "monthly_installments": "debt",
    "debt": "debt", "debt_installment": "debt", "need": "expense",
    "emergency_fund": "savings", "savings_balance": "savings", "reserve_deposit": "cashflow_event",
}
_DEFAULT_FIELDS = {"income": "monthly_income", "expense": "monthly_expenses", "debt": "debt",
                   "savings": "savings_balance", "cashflow_event": "need"}


class TurnUnderstandingProvider(Protocol):
    def route(self, question: str, turns=(), *, trace_id=None) -> OrchestratorDecision: ...


def parse_claims(doc, question):
    fields = {"financial_claims", "conversation_intent", "advisory_query"}
    if fields & doc.keys() and not fields <= doc.keys():
        raise ValueError("incomplete extraction")
    claims = doc.get("financial_claims", [])
    intent = doc.get("conversation_intent", "advisory")
    advisory = doc.get("advisory_query")
    if (not isinstance(claims, list) or len(claims) > 40 or intent not in
            {"registration", "advisory", "mixed", "other"}):
        raise ValueError("invalid extraction")
    if intent == "mixed":
        if not isinstance(advisory, str) or not 4 <= len(advisory.strip()) <= 500 or len(advisory.splitlines()) != 1:
            raise ValueError("invalid advisory query")
    elif advisory is not None:
        raise ValueError("unexpected advisory query")
    normalized = " ".join(_normalized_command(question).split()) if question is not None else None
    result = []
    for item in claims:
        required = {"kind", "amount_text", "unit_hint", "ownership", "period"}
        if not isinstance(item, dict) or not required <= item.keys() <= required | {"field_hint"}:
            raise ValueError("invalid claim fields")
        claim = FinancialClaim(**item)
        if (claim.kind not in _DEFAULT_FIELDS or claim.unit_hint not in {"toman", "rial", "unknown"}
                or claim.ownership not in {"self", "hypothetical", "third_party", "unclear"}
                or claim.period not in {"monthly", "one_time", "unknown"}
                or not isinstance(claim.amount_text, str) or not 1 <= len(claim.amount_text.strip()) <= 128
                or claim.field_hint is not None and _FIELDS.get(claim.field_hint) != claim.kind):
            raise ValueError("invalid claim")
        literal = " ".join(_normalized_command(claim.amount_text).split())
        if normalized is not None and not re.search(r"(?<![\w−+-])" + re.escape(literal) + r"(?!\w)", normalized):
            raise ValueError("nonliteral amount")
        if claim_to_event(claim) is None:
            raise ValueError("invalid literal amount")
        result.append(claim)
    return tuple(result), intent, advisory


def claim_to_event(claim):
    amount = parse_colloquial_amount(claim.amount_text, "rial" if claim.unit_hint == "rial" else "toman")
    if amount is None:
        return None
    field = claim.field_hint or _DEFAULT_FIELDS[claim.kind]
    # One-time income/expense needs a category, not an overwrite of the monthly profile.
    if field in {"monthly_income", "monthly_expenses"} and claim.period == "one_time":
        field = "need"
    return LedgerEvent(field, amount)


def _literal_candidates(text):
    # Literal span enumeration delegates every numeric decision to the calculator.
    tokens = list(re.finditer(r"[^\s،؛!?؟]+", text))
    for start, token in enumerate(tokens):
        for end in range(min(len(tokens), start + 16), start, -1):
            raw = text[token.start():tokens[end - 1].end()].strip("،؛,.!?؟")
            if raw.split()[-1:] in (["است"], ["هست"], ["شد"], ["شده"]):
                continue
            if parse_colloquial_amount(raw) is not None:
                yield start, end, raw


# Offline product commands are explicit, bounded utterances. General dialogue remains routed.
_VIEW_COMMANDS = (
    ("financial_health_summary", r"(?:وضعیت مالی(?:م| من)?|سلامت مالی(?:م| من)?|خلاصه مالی(?:م| من)?)"),
    ("competency_ladder", r"(?:پلکان توانمندی(?: مالی)?(?: من)?|پله مالی(?:م| من)?)"),
    ("coaching_roadmap", r"(?:نقشه راه(?:م| من)?|برنامه مالی(?:م| من)?)"),
    ("checkin_progress", r"(?:گزارش پیشرفت(?: و چک این)?(?: من)?|چک این(?: من|م)?)"),
    ("action_checklist", r"(?:اقدام(?: های)?(?: این هفته| ۳۰ روزه)(?: ام|م| من)?|فهرست اقدام(?: ها)?(?:یم|ی من)?)"),
    ("ledger_summary", r"(?:تراکنش(?: های)?(?: این ماه)(?:م| من)?|دفتر تراکنش(?: من)?)"),
    ("plan_quota_status", r"(?:سهمیه(?: و پلن)?(?:م| من)?|پلن(?: و سهمیه)?(?:م| من)?)"),
    ("consultation_package_preview", r"(?:پرونده ?ام رو بفرست برای دکتر(?: مشاور)?|پکیج مشاوره(?: دکتر)?|درخواست مشاوره(?: دکتر)?)"),
    ("assessment_card", r"(?:(?:یه |یک )?آزمون مالی(?: برام بیار)?|ادامه آزمون(?: مالی)?)"),
    ("learning_recommendation", r"(?:کدوم درس رو بخونم|درس (?:بعدی|پیشنهادی)(?: من)?)"),
)
_VIEW_SUFFIX = r"(?: (?:رو|را))?(?: (?:نشون بده|نشان بده|چطوره|چگونه است|چیه|چیست|چقدر مونده|چقدر مانده))?"


def offline_views(question):
    text = _normalized_command(question)
    text = " ".join(re.sub(r"[َُِّْٔ؟?!.،]", "", text).split())
    return tuple(view for view, pattern in _VIEW_COMMANDS if re.fullmatch(pattern + _VIEW_SUFFIX, text))


class DeterministicTurnUnderstandingProvider:
    """Offline financial grammar, with conservative ownership and advisory separation."""
    def route(self, question, turns=(), *, trace_id=None):
        from .router import is_hypothetical
        from .schemas import OrchestratorDecision

        default = OrchestratorDecision("CALL_RAG", "FOLLOW_UP_RAG" if turns else "FINANCIAL_KB",
                                       standalone_query=" ".join(question.split())[:500],
                                       fallback_used=True)
        if is_hypothetical(question):
            return default
        views = offline_views(question)
        if views:
            return OrchestratorDecision("DIRECT_REPLY", "COACH_VIEW", reply_text="نمای درخواستی آماده است.",
                                        requested_views=views, fallback_used=True)
        from .qualitative import offline_facts
        facts = offline_facts(question)
        if facts:
            advisory = re.split(r'[،؛]|\s+و\s+', question)[-1].strip() if question.rstrip().endswith(('?', '؟')) else None
            default = replace(default, qualitative_facts=facts,
                              conversation_intent='mixed' if advisory else 'registration', advisory_query=advisory)
        events = parse_financial_declarations(question)
        statement, advisory = question, None
        if not events:
            # Find a complete declaration prefix; the remaining question is retained.
            boundaries = [match.start() for match in re.finditer(r"\s+|[،؛]", question)]
            for end in reversed(boundaries + [len(question)]):
                prefix = question[:end].rstrip(" ،؛")
                tail = question[end:].strip(" ،؛")
                if tail and not question.rstrip().endswith(("?", "؟")):
                    continue
                found = parse_financial_declarations(prefix)
                if not found:
                    event = parse_financial_declaration(prefix, allow_unmarked=True)
                    found = (event,) if event else ()
                if found:
                    events, statement, advisory = found, prefix, tail or None
                    break
        if not events:
            return default
        candidates = list(_literal_candidates(statement))
        claims, cursor = [], 0
        for event in events:
            if event.amount is None:
                continue
            match = next(((start, end, raw) for start, end, raw in candidates
                          if start >= cursor and parse_colloquial_amount(raw) == event.amount), None)
            if match is None:
                continue
            _, cursor, raw = match
            ownership = "self" if parse_financial_declarations(statement) else "unclear"
            claims.append(FinancialClaim(_FIELDS[event.kind], raw, "unknown", ownership,
                          "monthly" if event.kind.startswith("monthly_") else "unknown", event.kind))
        if not claims:
            return default
        if advisory:
            return replace(default, financial_claims=tuple(claims), conversation_intent="mixed",
                           advisory_query=advisory, standalone_query=advisory)
        return OrchestratorDecision("CLARIFY", "PERSONAL_CALC_NEEDED",
                                    reply_text="مبلغ را برای ثبت بررسی می‌کنم.",
                                    fallback_used=True, financial_claims=tuple(claims),
                                    conversation_intent="registration", qualitative_facts=facts)
