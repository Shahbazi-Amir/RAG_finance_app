"""Deterministic financial-health metrics for whole-toman inputs."""

from fractions import Fraction
from math import ceil

from .config import FORMULA, Formula


def monthly_surplus(income: int, expenses: int, installments: int) -> int:
    return income - expenses - installments


def calc_financial_health(
    monthly_income_toman: int,
    monthly_expenses_toman: int,
    monthly_installments_toman: int,
    emergency_fund_toman: int,
    *,
    formula: Formula = FORMULA,
) -> dict:
    """Monthly expenses exclude installments. Undefined ratios are returned as None."""
    values = (monthly_income_toman, monthly_expenses_toman,
              monthly_installments_toman, emergency_fund_toman)
    if any(type(value) is not int for value in values):
        raise ValueError("financial inputs must be whole tomans")
    income, expenses, installments, fund = (max(0, value) for value in values)
    outflow = expenses + installments
    savings = monthly_surplus(income, expenses, installments)
    dti = Fraction(installments, income) if income else None
    savings_rate = Fraction(savings, income) if income else None
    months = Fraction(fund, outflow) if outflow else None
    score = 0
    if income:
        components = (
            max(0, 1 - max(0, dti - formula.dti) / (1 - formula.dti)),
            max(0, min(1, savings_rate / formula.savings_rate)),
            min(1, months / formula.emergency_months) if months is not None else 1,
        )
        score = round(100 * sum(value * weight for value, weight in zip(
            components, formula.weights, strict=True)) / sum(formula.weights))
    if score >= formula.green_score:
        status = "سبز"
    elif score >= formula.yellow_score:
        status = "زرد"
    else:
        status = "قرمز"
    return {
        "formula_version": formula.formula_version,
        "dti": round(float(dti), 6) if dti is not None else None,
        "savings_rate": round(float(savings_rate), 6) if savings_rate is not None else None,
        "emergency_coverage_months": round(float(months), 6) if months is not None else None,
        "score": score,
        "status": status,
        "gaps": {
            "installment_reduction_toman": max(0, ceil(installments - income * formula.dti)),
            "monthly_savings_shortfall_toman": max(0, ceil(income * formula.savings_rate - savings)),
            "emergency_fund_shortfall_toman": max(0, ceil(outflow * formula.emergency_months - fund)),
        },
    }
