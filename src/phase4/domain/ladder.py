"""Estimate financial capability and suggest the next evidence-linked learning goal."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from operator import eq, ge, le

from .validator import load_configuration


TAXONOMY, LADDER, _ = load_configuration()
_OPERATORS = {"eq": eq, "gte": ge, "lte": le}


@dataclass(frozen=True)
class LadderPosition:
    current_id: str | None
    current_title: str | None
    next_title: str | None
    focus: str
    topic: str


def _data(value):
    return value if isinstance(value, Mapping) else {}


def _number(value):
    if type(value) is int or (type(value) is float and isfinite(value)):
        return value
    return None


def _indicators(snapshot, assessment):
    metrics = _data(snapshot.get("computed_metrics"))
    observations = _data(assessment.get("observations"))
    income = _number(snapshot.get("monthly_income_toman"))
    dti = _number(metrics.get("dti"))
    savings = _number(metrics.get("savings_rate"))
    months = _number(metrics.get("emergency_coverage_months"))
    cashflow = observations.get("cashflow")
    rollover = observations.get("rollover")
    goal_capacity = observations.get("goal_capacity")
    has_income = income > 0 if income is not None else (True if dti is not None else None)
    if has_income is None and cashflow in ("deficit", "balanced", "surplus"):
        has_income = cashflow != "deficit"
    nonnegative = savings >= 0 if savings is not None else (
        cashflow != "deficit" if cashflow in ("deficit", "balanced", "surplus") else None)
    if nonnegative is False and rollover is True:
        has_income = False  # A deficit funded by repeat borrowing blocks advancement.
    elif income is not None and income > 0 and dti is None and nonnegative is None:
        has_income = None  # Income alone cannot establish a capability stage.
    if months is None and observations.get("reserve_band") == "three_plus":
        months = 3
    return {
        "has_income": has_income, "dti": dti, "savings_rate": savings, "nonnegative_cashflow": nonnegative,
        "emergency_months": months, "rollover": rollover if type(rollover) is bool else None,
        "goal_capacity": goal_capacity if type(goal_capacity) is bool else None,
    }


def _qualifies(stage, data):
    for rule in stage["indicators"]:
        value = data[rule["indicator"]]
        if value is None:
            if not rule.get("optional"):
                return False
        elif not _OPERATORS[rule["op"]](value, rule["target"]):
            return False
    return True


def assess_ladder(snapshot=None, assessment_result=None):
    """Return no economic stage when the available evidence is only a quiz score."""
    stages = LADDER["stages"]
    result = _data(assessment_result)
    indicators = _indicators(_data(snapshot), result)
    current = None
    if indicators["has_income"] is not None:
        current = stages[0]
        for stage in stages[1:]:
            if not _qualifies(stage, indicators):
                break
            current = stage
    focus_stage = stages[0]
    next_stage = None
    if current is not None:
        rank = stages.index(current)
        next_stage = stages[rank + 1] if rank + 1 < len(stages) else None
        focus_stage = current
    dimension = focus_stage["dimension"]
    if current is None:
        scores = _data(result.get("dimension_scores"))
        measured = [(score, key) for key in TAXONOMY["dimensions"]
                    if (score := _number(scores.get(key))) is not None and 0 <= score <= 100]
        if measured:
            dimension = min(measured)[1]
    return LadderPosition(
        current["id"] if current else None,
        current["title"] if current else None,
        next_stage["title"] if next_stage else stages[0]["title"] if current is None else None,
        focus_stage["focus"] if current else "خودارزیابی و ثبت تصویر مالی فعلی",
        TAXONOMY["dimensions"][dimension]["label"],
    )


def stage_actions(position):
    stage = next((stage for stage in LADDER["stages"] if stage["id"] == position.current_id),
                 LADDER["stages"][0])
    return stage["actions"]
