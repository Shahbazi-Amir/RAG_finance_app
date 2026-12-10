"""Convert Persian currency input to whole tomans."""

import re
from fractions import Fraction


MAX_TOMAN = 2**63 - 1
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫٬ي", "01234567890123456789.,ی")
_PERSIAN = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_UNITS = {"ریال": "rial", "تومان": "toman", "rial": "rial", "toman": "toman"}
_SCALES = {"هزار": 1_000, "میلیون": 1_000_000, "میلیارد": 1_000_000_000}
_AMOUNT = re.compile(
    r"(?P<number>[+-]?(?:[0-9]{1,3}(?P<separator>[ ,_])[0-9]{3}"
    r"(?:(?P=separator)[0-9]{3})*|[0-9]+)(?:\.[0-9]+)?)"
    r"\s*(?P<scale>هزار|میلیون|میلیارد)?\s*(?P<unit>ریال|تومان|rial|toman)?"
)


def normalize_unit(unit: str) -> str:
    if isinstance(unit, str):
        normalized = _UNITS.get(unit.strip().translate(_DIGITS).lower())
        if normalized:
            return normalized
    raise ValueError("invalid currency unit")


def normalize_toman(value: int | str, default_unit: str = "toman") -> int:
    """An explicit unit overrides the default. Round half tomans away from zero."""
    unit = normalize_unit(default_unit)
    if type(value) is not int and not isinstance(value, str):
        raise ValueError("invalid currency amount")
    if type(value) is int and abs(value) > MAX_TOMAN * 10 + 4:
        raise ValueError("currency amount out of range")
    raw = str(value)
    if len(raw) > 128:
        raise ValueError("currency amount too long")
    match = _AMOUNT.fullmatch(" ".join(raw.translate(_DIGITS).lower().split()))
    if match is None:
        raise ValueError("invalid currency amount")
    number = match["number"]
    if match["separator"]:
        number = number.replace(match["separator"], "")
    amount = Fraction(number) * _SCALES.get(match["scale"], 1)
    if _UNITS.get(match["unit"], unit) == "rial":
        amount /= 10
    rounded = int(abs(amount) + Fraction(1, 2))
    if rounded > MAX_TOMAN:
        raise ValueError("currency amount out of range")
    return -rounded if amount < 0 else rounded


def format_toman(amount: int) -> str:
    """Render a whole-toman amount in familiar Persian denominations."""
    if type(amount) is not int or abs(amount) > MAX_TOMAN:
        raise ValueError("invalid currency amount")
    prefix = "منفی " if amount < 0 else ""
    remainder = abs(amount)
    parts = []
    for label, scale in reversed(_SCALES.items()):
        group, remainder = divmod(remainder, scale)
        if group:
            parts.append(f"{str(group).translate(_PERSIAN)} {label}")
    if remainder or not parts:
        parts.append(str(remainder).translate(_PERSIAN))
    return prefix + " و ".join(parts) + " تومان"
