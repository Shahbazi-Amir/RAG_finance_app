"""Validate literal, explicit profile updates selected by the preview tool router."""

import re
from unicodedata import normalize

from src.phase4.calculators.currency import normalize_toman


_AMOUNT = r"[0-9۰-۹٠-٩][0-9۰-۹٠-٩,٬_٫. ]*(?:\s*(?:هزار|میلیون|میلیارد))?(?:\s*(?:تومان|ریال))?"
_FIELDS = {
    "درآمد": "monthly_income",
    "هزینه": "monthly_expenses",
    "هزینه ها": "monthly_expenses",
    "قسط": "monthly_installments",
    "اقساط": "monthly_installments",
    "موجودی صندوق اضطراری": "emergency_fund",
}
_PERSONAL_LABEL = rf"(?P<label>{'|'.join(_FIELDS)})(?: ماهانه)?(?: من| ام|ام|م)"
_ABSOLUTE = re.compile(
    rf"{_PERSONAL_LABEL}(?: برابر| شده| به)?[: ]+(?P<amount>{_AMOUNT})"
    rf"(?:\s+(?:است|شد|شده|شده است|رسید))?"
)
_RECORD = re.compile(rf"{_PERSONAL_LABEL} را (?P<amount>{_AMOUNT})\s+ثبت کن")
_DEPOSIT = re.compile(rf"(?P<amount>{_AMOUNT})\s+به صندوق اضطراری(?: من)? اضافه کن")
_BASE = ("monthly_income", "monthly_expenses", "monthly_installments", "emergency_fund")
_MAX = 2**63 - 1


def parse_profile_update(question):
    """Recognize only complete, explicit profile commands and first-person declarations."""
    question = normalize("NFC", question).replace("\u0654", "").replace("\u200c", " ")
    updates = {}
    for statement in re.split(r"[؛;،\n]", question):
        text = " ".join(statement.strip(" .! ").split())
        deposit = _DEPOSIT.fullmatch(text)
        exact = deposit or _ABSOLUTE.fullmatch(text) or _RECORD.fullmatch(text)
        if not exact:
            return {}
        field = "emergency_fund" if deposit else _FIELDS[exact["label"]]
        if field in updates:
            return {}
        try:
            amount = normalize_toman(exact["amount"])
        except ValueError:
            return {}
        if not 0 <= amount <= _MAX or deposit and amount == 0:
            return {}
        updates[field] = amount, bool(deposit)
    return updates


def proposed_amounts(question, snapshot):
    """Return canonical final amounts, never values from conditional/public examples."""
    updates = parse_profile_update(question)
    if snapshot is None and set(updates) != set(_BASE):
        return {}
    final = {}
    for field, (amount, deposit) in updates.items():
        if deposit:
            if snapshot is None:
                return {}
            amount += snapshot["emergency_fund_toman"]
        if amount > _MAX:
            return {}
        final[field] = amount
    return final


def profile_payload(snapshot, amounts):
    """Expand a validated patch using the unchanged amounts from its base snapshot."""
    return {
        **{field: str(amounts[field] if field in amounts else snapshot[field + "_toman"]) for field in _BASE},
        "currency_input_unit": "toman",
        # Keep the existing detailed-profile path and the emergency balance in sync.
        "emergency_fund_balance": str(amounts["emergency_fund"] if "emergency_fund" in amounts
                                      else snapshot["emergency_fund_toman"]),
    }
