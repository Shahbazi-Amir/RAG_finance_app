"""Parse explicit financial declarations and one-off bank transaction alerts."""

import re
from dataclasses import dataclass
from functools import lru_cache

from .chat_profile import _AMOUNT, _normalized_command, parse_profile_update
from .currency import MAX_TOMAN, normalize_toman


@dataclass(frozen=True)
class LedgerEvent:
    kind: str
    amount: int | None
    essential: bool = False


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


# Strict whole-sentence declarations, never keyword routing of general questions.
_WORDS = dict(zip(
    "صفر یک دو سه چهار پنج شش هفت هشت نه ده یازده دوازده سیزده چهارده پانزده شانزده هفده هجده نوزده بیست سی چهل پنجاه شصت هفتاد هشتاد نود صد دویست سیصد چهارصد پانصد ششصد هفتصد هشتصد نهصد".split(),
    [*range(21), *range(30, 100, 10), *range(100, 1000, 100)],
))
_SCALES = {"هزار": 1000, "میلیون": 1000000, "میلیارد": 1000000000}
_LABELS = {
    "monthly_income": r"درآمد|حقوق|دریافتی|واریزی حقوق",
    "monthly_expenses": r"هزینه های اصلی|هزینه های ضروری|هزینه ها|هزینه|خرج|اجاره|مخارج|خرج ماهانه",
    "monthly_installments": r"قسط|اقساط",
    "debt": r"بدهی|بدهکار|قرض|مقروض|وام",
    "emergency_fund": r"موجودی صندوق اضطراری|صندوق اضطراری|ذخیره",
    "savings_balance": r"پس انداز",
}
_PERSONAL = r"(?: من| ام|ام|م)"
_NEED = r"(?:لازم دارم|نیاز دارم|باید بخرم|پول لازمم|پول لازم دارم)"
_END = r"(?: (?:است|هست|شد|شده|تومان است))?"
_AMOUNT_WORD = r"[\w۰-۹٠-٩.,٬٫ ]+"


def parse_colloquial_amount(text: str, default_unit="toman") -> int | None:
    raw = " ".join(_normalized_command(text).strip(" .! ").split())
    raw = re.sub(r" (?:است|هست|شد|شده)$", "", raw)
    raw = re.sub(r"(?<=\d)\s*م(?=\s|$)", " میلیون", raw)
    try:
        value = normalize_toman(raw, default_unit)
        return value if 0 <= value <= MAX_TOMAN else None
    except ValueError:
        pass
    unit = default_unit
    if raw.endswith((" تومان", " ریال")):
        raw, suffix = raw.rsplit(" ", 1)
        unit = "rial" if suffix == "ریال" else "toman"
    tokens = raw.split()
    if not tokens:
        return None
    total = group = previous_word = 0
    last_scale = MAX_TOMAN
    expect_word = True
    for token in tokens:
        if token == "و":
            if expect_word:
                return None
            expect_word = True
            continue
        if token in _SCALES:
            scale = _SCALES[token]
            if expect_word or not group or scale >= last_scale:
                return None
            total += group * scale
            group = previous_word = 0
            last_scale = scale
        elif token in _WORDS:
            number = _WORDS[token]
            if not expect_word or (previous_word and number >= previous_word):
                return None
            group += number
            previous_word = number
        else:
            return None
        expect_word = False
    if expect_word:
        return None
    try:
        return normalize_toman(total + group, unit)
    except ValueError:
        return None


def parse_financial_declaration(text: str, *, allow_unmarked=False) -> LedgerEvent | None:
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 2000 or any(c in text for c in '؟?"«»\n؛،'):
        return None
    sentence = " ".join(_normalized_command(text).strip(" .! ").split())
    installment = re.fullmatch(r"(?:بدهی(?: من|م)?|قرض(?: من|م)?) (.*?) ?قسطی(?: است| هست|ه)?", sentence)
    installment = installment or re.fullmatch(r"(?:بدهی|قرض) قسطی دارم(?: (.+))?", sentence)
    if installment:
        raw = (installment[1] or "").strip()
        amount = parse_colloquial_amount(raw) if raw else None
        if not raw or amount is not None:
            return LedgerEvent("debt_installment", amount)
    if re.fullmatch(r"(?:قرض|وام|بدهی) دارم|بدهکارم|مقروضم", sentence):
        return LedgerEvent("debt", None)
    for pattern in (rf"(?P<amount>{_AMOUNT_WORD}) {_NEED}", rf"{_NEED} (?P<amount>{_AMOUNT_WORD})"):
        match = re.fullmatch(pattern, sentence)
        if match and (amount := parse_colloquial_amount(match["amount"])) is not None:
            return LedgerEvent("need", amount)
    for kind, labels in _LABELS.items():
        # Keep existing formal '... من ... شد' proposals in their review flow.
        personal = rf"(?:{labels})(?: ماهانه)?{_PERSONAL}(?: ماهانه)?"
        if allow_unmarked:
            personal = rf"(?:{personal}|(?:{labels})(?: ماهانه)?)"
        if kind == "debt":
            personal = rf"(?:{personal}|(?:قرض|وام|بدهی) دارم|بدهی|قرض)"
            reverse = re.fullmatch(rf"(?P<amount>{_AMOUNT_WORD}) (?:بدهکارم|مقروضم|قرض دارم|وام دارم)", sentence)
            if reverse and (amount := parse_colloquial_amount(reverse["amount"])) is not None:
                return LedgerEvent("debt", amount)
        match = re.fullmatch(rf"(?P<label>{personal})(?: (?:هم|شد|رسید به|به|برابر))?[: ]+(?P<amount>{_AMOUNT_WORD}){_END}", sentence)
        if not match:
            continue
        if kind != "debt" and " من" in match["label"] and sentence.endswith(" شد"):
            continue
        amount = parse_colloquial_amount(match["amount"])
        if amount is not None:
            field = kind
            return LedgerEvent(field, amount, essential=field == "monthly_expenses" and bool(re.match(r"هزینه های (?:اصلی|ضروری)", match["label"])))
    return None



def parse_financial_declarations(text: str) -> tuple[LedgerEvent, ...]:
    """Segment a fully financial first-person message, including unpunctuated declarations.

    Every non-connector token must belong to a valid declaration. This avoids
    extracting personal updates from questions, hypothetical examples or quotes.
    """
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 2000 or any(c in text for c in '؟?"«»'):
        return ()
    if re.search(r"(?:ثبت|ذخیره)(?:ش)?\s*کن[.! ]*$", text):
        return ()
    sentence = _normalized_command(text)
    sentence = re.sub(r"(?<!\d),|,(?!\d)|[،؛;\n]|(?<!\d)\.(?!\d)", " | ", sentence)
    tokens = sentence.strip(" .! ").split()
    if tokens and tokens[0] in {"ببین", "ببینید", "خب", "خوب"}:
        tokens = tokens[1:]
        if tokens and tokens[0] == "|":
            tokens = tokens[1:]

    @lru_cache(maxsize=None)
    def segment(start):
        if start == len(tokens):
            return ()
        if tokens[start] in {"و", "|"}:
            if not start:
                return None
            while start < len(tokens) and tokens[start] in {"و", "|"}:
                start += 1
            return segment(start)
        # A declaration is short; prefer the longest valid amount so 'صد و بیست'
        # stays together. The complete remainder must also be understood.
        for end in range(min(len(tokens), start + 40), start, -1):
            candidate = tokens[start:end]
            if "|" in candidate or candidate[-1] == "و":
                continue
            event = parse_financial_declaration(" ".join(candidate))
            if event is None:
                continue
            tail = segment(end)
            if tail is not None:
                return (event, *tail)
        return None

    return segment(0) or ()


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
    declaration = parse_financial_declaration(text)
    if declaration and declaration.kind not in {"debt", "debt_installment", "need", "savings_balance"}:
        return declaration
    # Formal profile updates and imperative deposits remain reviewable proposals.
    if re.search(r"\bمن\b", sentence):
        return None
    sentence = _RECURRENCE.sub(r"\g<label> به ", sentence)
    updates = parse_profile_update(sentence)
    if len(updates) != 1:
        return None
    field, (amount, additive) = next(iter(updates.items()))
    return None if additive else LedgerEvent(field, amount)
