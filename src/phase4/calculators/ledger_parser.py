"""Parse explicit financial declarations and one-off bank transaction alerts."""

import re
from dataclasses import dataclass

from .chat_profile import _AMOUNT, _normalized_command, parse_profile_update
from .currency import normalize_toman


@dataclass(frozen=True)
class LedgerEvent:
    kind: str
    amount: int


_DEPOSIT = re.compile(
    rf"(?:امروز\s+)?(?P<amount>{_AMOUNT})\s+(?:برای|به) صندوق اضطراری(?: من)?"
    r"\s+(?:کنار گذاشتم|واریز کردم|اضافه کردم)"
)
_RECURRENCE = re.compile(
    r"^(?P<label>(?:درآمد|حقوق|هزینه|قسط|اقساط)(?: ماهانه)?(?: من| ام|ام|م))\s+(?:شد|رسید به)\s+"
)
_SMS = re.compile(
    rf"(?:مبلغ\s+)?(?P<direction>واریز|برداشت)(?:\s+(?:به|از) حساب)?\s*[:：]?\s*"
    rf"(?P<amount>[0-9۰-۹٠-٩][0-9۰-۹٠-٩,٬ ]*)\s*(?:ریال|﷼|IRR)", re.IGNORECASE,
)
_SMS_METADATA = re.compile(r"(?:بانک|مانده|موجودی|حساب|کارت|شماره|تاریخ|زمان|ساعت|پیگیری|شناسه)\b")


def parse_ledger_event(text: str, source: str) -> LedgerEvent | None:
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 2000:
        return None
    if source == "sms":
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        transactions = [match for line in lines if (match := _SMS.fullmatch(line))]
        if len(transactions) != 1 or any(not (_SMS.fullmatch(line) or _SMS_METADATA.match(line)) for line in lines):
            return None
        match = transactions[0]
        try:
            amount = normalize_toman(match["amount"], "rial")
        except ValueError:
            return None
        return LedgerEvent("credit" if match["direction"] == "واریز" else "debit", amount) if amount > 0 else None
    if source != "chat" or any(char in text for char in '؟?"«»\n؛'):
        return None
    if re.search(r"(?:ثبت|ذخیره)(?:ش)?\s*کن[.! ]*$", text):
        return None
    sentence = " ".join(_normalized_command(text).strip(" .! ").split())
    deposit = _DEPOSIT.fullmatch(sentence)
    if deposit:
        try:
            amount = normalize_toman(deposit["amount"])
        except ValueError:
            return None
        return LedgerEvent("reserve_deposit", amount) if amount > 0 else None
    # Formal profile updates and imperative deposits remain reviewable proposals.
    if re.search(r"\bمن\b", sentence):
        return None
    sentence = _RECURRENCE.sub(r"\g<label> به ", sentence)
    updates = parse_profile_update(sentence)
    if len(updates) != 1:
        return None
    field, (amount, additive) = next(iter(updates.items()))
    return None if additive else LedgerEvent(field, amount)
