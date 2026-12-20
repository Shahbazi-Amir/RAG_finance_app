"""Decision contract for the orchestrator."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .qualitative import QualitativeFact

MEMAR_CARDS = frozenset({"purchase_filter_card", "three_funds_card", "investment_charter_card"})

CHAT_VIEWS = (
    "financial_health_summary", "competency_ladder", "coaching_roadmap", "checkin_progress",
    "action_checklist", "ledger_summary", "assessment_card", "learning_recommendation",
    "consultation_package_preview", "plan_quota_status",
)

ALLOWED_ACTIONS = frozenset({"DIRECT_REPLY", "CLARIFY", "CALL_RAG"})
INTENT_ACTIONS = {
    "COACH_VIEW": {"DIRECT_REPLY"},
    "GREETING_SMALLTALK": {"DIRECT_REPLY"},
    "IDENTITY_CAPABILITIES": {"DIRECT_REPLY"},
    "INCOMPLETE_OR_AMBIGUOUS": {"CLARIFY"},
    "OUT_OF_SCOPE": {"DIRECT_REPLY"},
    "INVESTMENT_SIGNAL_GUARDRAIL": {"DIRECT_REPLY"},
    "FOLLOW_UP_RAG": {"CALL_RAG"},
    "FINANCIAL_KB": {"CALL_RAG"},
    "PERSONAL_CALC_NEEDED": {"CLARIFY", "CALL_RAG"},
}
ALLOWED_INTENTS = frozenset(INTENT_ACTIONS)


@dataclass(frozen=True)
class FinancialClaim:
    kind: str
    amount_text: str
    unit_hint: str
    ownership: str
    period: str
    field_hint: str | None = None


@dataclass(frozen=True)
class OrchestratorDecision:
    action: str
    intent: str
    reply_text: str | None = None
    standalone_query: str | None = None
    safety_flag: str | None = None
    fallback_used: bool = False
    latency_ms: int = 0

    memar_card: str | None = None
    retrieval_queries: tuple[str, ...] = ()

    financial_claims: tuple[FinancialClaim, ...] = ()
    conversation_intent: str = "advisory"
    advisory_query: str | None = None
    qualitative_facts: tuple["QualitativeFact", ...] = ()
    requested_views: tuple[str, ...] = ()
