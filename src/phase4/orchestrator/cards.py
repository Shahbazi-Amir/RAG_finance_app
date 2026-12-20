"""Build bounded, owner-private chat presentation from deterministic facts."""

from dataclasses import dataclass
from math import isfinite
from typing import Callable
import re

from src.phase4.calculators.currency import normalize_toman
from src.phase4.calculators.health import calc_financial_health
from src.phase4.orchestrator.schemas import MEMAR_CARDS
from src.phase4.domain.ladder import LADDER, assess_ladder, stage_actions


_LABELS = {
    "income": r"درآمد(?:[ \u200c]+ماهانه)?م?",
    "expenses": r"هزینه(?:[ \u200c]*های)?(?:[ \u200c]+ماهانه)?(?:[ \u200c]*ام)?|خرجم",
    "installments": r"اقساط(?:[ \u200c]+ماهانه)?م?|قسط(?:[ \u200c]+ماهانه)?م?",
    "fund": r"(?:موجودی[ \u200c]+)?صندوق[ \u200c]+اضطراری(?:[ \u200c]*ام)?",
}
_DIGITS = "0-9۰-۹٠-٩"
_FIELD = re.compile(
    r"(?<!\w)(?:" + "|".join(f"(?P<{key}>{label})" for key, label in _LABELS.items())
    + rf")(?!\w)\s*(?:(?:حدود|برابر با|مبلغ)\s+|[:=]\s*)?"
    + rf"(?P<amount>[+-]?[{_DIGITS}](?:[{_DIGITS} ,٬_٫.]*[{_DIGITS}])?"
    + r"\s*(?:هزار|میلیون|میلیارد)?(?:\s*(?:ریال|تومان))?)(?:ه\b)?"
    + rf"(?![{_DIGITS}A-Za-z٬_٫])"
)
_REVERSE_INSTALLMENT = re.compile(
    rf"(?<![\w٬٫])(?P<amount>[+-]?[{_DIGITS}](?:[{_DIGITS} ,٬_٫.]*[{_DIGITS}])?"
    r"\s*(?:هزار|میلیون|میلیارد)?(?:\s*(?:ریال|تومان))?)\s+قسط\s+می[ \u200c]*(?:دهم|دم)\b"
)
_STAGES = {item["title"] for item in LADDER["stages"]}
_ACTIONS = {(task["title"], task["category"]) for stage in LADDER["stages"] for task in stage["actions"]}


@dataclass(frozen=True)
class ChatPresentation:
    summary: str
    ui_cards: list[dict]
    local_reply: str | None = None
    answer_style: str = "standard"
    profile_enabled: bool = False
    documents_enabled: bool = False
    private_brief_loader: Callable[[], dict | None] | None = None


def message_finances(question):
    """Read only explicitly paired finance labels and amounts, without guessing missing fields."""
    if len(question) > 2000:
        return None
    values = {}
    flagged = set()
    matches = [(next(key for key in _LABELS if match[key] is not None), match["amount"])
               for match in _FIELD.finditer(question)]
    if not any(key == "installments" for key, _ in matches):
        matches.extend(("installments", match["amount"]) for match in _REVERSE_INSTALLMENT.finditer(question))
    if not matches:
        return None
    for key, raw in matches:
        try:
            amount = normalize_toman(raw)
        except ValueError:
            flagged.add(key)
            continue
        if amount < 0 or key in values and values[key] != amount:
            flagged.add(key)
        values[key] = amount
    return {key: value for key, value in values.items() if key not in flagged}


def _facts(snapshot, figures):
    if figures is None:
        return snapshot, "profile", None
    if not {"income", "installments"} <= figures.keys():
        return None, "message", "برای محاسبه، درآمد و مجموع اقساط ماهانه را هرکدام با یک مبلغ مشخص وارد کنید."
    income, installments = figures["income"], figures["installments"]
    complete = figures.keys() == _LABELS.keys()
    metrics = calc_financial_health(income, figures.get("expenses", 0), installments, figures.get("fund", 0))
    if not complete:
        metrics = {"dti": metrics["dti"]}
    missing = " و ".join(label for key, label in (
        ("expenses", "هزینهٔ ماهانه"), ("fund", "موجودی صندوق اضطراری"),
    ) if key not in figures)
    description = ("شاخص‌ها از چهار مبلغ این پیام محاسبه شدند." if complete else
                   f"نسبت قسط به درآمد از مبالغ همین پیام محاسبه شد. برای ارزیابی کامل، {missing} را هم وارد کنید.")
    if income == 0:
        description = "برای درآمد صفر، نسبت قسط به درآمد و نرخ پس‌انداز قابل محاسبه نیستند."
    return {"monthly_income_toman": income, "computed_metrics": metrics}, "message", description


def build_presentation(snapshot=None, assessment=None, *, figures=None, summary=""):
    facts, origin, reply = _facts(snapshot, figures)
    metrics = facts["computed_metrics"] if facts else {}
    cards = []
    if metrics:
        health = {"kind": "financial_health", "origin": origin}
        for field in ("dti", "savings_rate", "emergency_coverage_months", "score", "status"):
            if field in metrics:
                health[field] = metrics[field]
        shortfall = metrics.get("gaps", {}).get("monthly_savings_shortfall_toman")
        if type(shortfall) is int and shortfall > 0:
            health["savings_shortfall_toman"] = str(shortfall)
        cards.append(health)
    partial_message = origin == "message" and "score" not in metrics
    position = assess_ladder(None, None) if partial_message else assess_ladder(facts, assessment)
    if position.current_title:
        cards.append({"kind": "capability_ladder", "current": position.current_title,
                      "next": position.next_title, "focus": position.focus})
    if not partial_message and (position.current_title or "score" in metrics or assessment):
        task = stage_actions(position)[0]
        cards.append({"kind": "action_30d", "title": task["title"], "category": task["category"]})
    return ChatPresentation(summary, project_ui_cards(cards), reply)


def memar_card(kind, result):
    if kind == "purchase_filter_card":
        return {"kind": kind, "annual_rate_pct": result["rules"]["memar_opportunity_cost_annual_rate_pct"]}
    if kind == "investment_charter_card":
        return {"kind": kind}
    funds = result["summary"]["three_funds"] if result["summary"] else None
    if funds is None:
        return {"kind": kind, "progress_pct": None, "is_emergency_complete": None, "rates_pct": None}
    return {"kind": kind, "progress_pct": funds["emergency_progress_pct"],
            "is_emergency_complete": funds["is_emergency_complete"], "rates_pct": funds["monthly_rates_pct"]}


def _number(value):
    return type(value) is int or (type(value) is float and isfinite(value))


def project_ui_cards(cards):
    """Reject extra fields so private records cannot slip into the wire projection."""
    if not isinstance(cards, list):
        return []
    from .schemas import CHAT_VIEWS
    private = [card for card in cards if isinstance(card, dict) and isinstance(card.get("kind"), str) and card["kind"] in CHAT_VIEWS]
    if private:
        from pydantic import TypeAdapter, ValidationError
        from apps.api.schemas import ChatCard
        adapter = TypeAdapter(ChatCard)
        projected = {}
        for card in private:
            try:
                projected.setdefault(card["kind"], adapter.validate_python(card).model_dump(mode="json"))
            except ValidationError:
                continue
        legacy = [card for card in cards if not isinstance(card, dict) or card.get("kind") not in CHAT_VIEWS]
        return [*projected.values(), *project_ui_cards(legacy)]
    if len(cards) > 3:
        return []
    valid = []
    kinds = set()
    for card in cards:
        if not isinstance(card, dict):
            continue
        kind = card.get("kind")
        if not isinstance(kind, str):
            continue
        if kind == "financial_health":
            metrics = {"dti", "savings_rate", "emergency_coverage_months", "score", "status"}
            accepted = (
                card.keys() <= metrics | {"kind", "origin", "savings_shortfall_toman"}
                and any(card.get(key) is not None for key in metrics)
                and card.get("origin") in ("profile", "message")
                and all(card.get(key) is None or _number(card[key])
                        for key in ("dti", "savings_rate", "emergency_coverage_months"))
                and (card.get("score") is None or type(card["score"]) is int and 0 <= card["score"] <= 100)
                and card.get("status") in (None, "سبز", "زرد", "قرمز")
                and ("savings_shortfall_toman" not in card
                     or isinstance(card["savings_shortfall_toman"], str)
                     and re.fullmatch(r"[1-9][0-9]{0,20}", card["savings_shortfall_toman"]))
            )
        elif kind == "capability_ladder":
            accepted = (
                card.keys() == {"kind", "current", "next", "focus"}
                and isinstance(card["current"], str) and card["current"] in _STAGES
                and (card["next"] is None or isinstance(card["next"], str) and card["next"] in _STAGES)
                and any(stage["title"] == card["current"] and stage["focus"] == card["focus"]
                        for stage in LADDER["stages"])
            )
        elif kind == "action_30d":
            accepted = (card.keys() == {"kind", "title", "category"}
                        and all(isinstance(card[key], str) for key in ("title", "category"))
                        and (card["title"], card["category"]) in _ACTIONS)
        elif kind in MEMAR_CARDS:
            def percent(value):
                return _number(value) and 0 <= value <= 100

            if kind == "purchase_filter_card":
                accepted = card.keys() == {"kind", "annual_rate_pct"} and percent(card["annual_rate_pct"])
            elif kind == "investment_charter_card":
                accepted = card.keys() == {"kind"}
            else:
                rates = card.get("rates_pct")
                accepted = (card.keys() == {"kind", "progress_pct", "is_emergency_complete", "rates_pct"}
                            and (card["progress_pct"] is None or percent(card["progress_pct"]))
                            and (card["is_emergency_complete"] is None or type(card["is_emergency_complete"]) is bool)
                            and (rates is None or isinstance(rates, dict) and rates.keys() == {"emergency", "savings", "giving"}
                                 and all(percent(value) for value in rates.values())))
        else:
            continue
        if accepted and kind not in kinds:
            kinds.add(kind)
            valid.append(dict(card))
    return valid
