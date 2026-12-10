"""Load and validate the versioned financial-health formula."""

from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path


@dataclass(frozen=True)
class Formula:
    formula_version: str
    dti: Fraction
    savings_rate: Fraction
    emergency_months: Fraction
    green_score: int
    yellow_score: int
    weights: tuple[Fraction, Fraction, Fraction]


def load_formula(path: Path = Path(__file__).with_name("thresholds.json")) -> Formula:
    data = json.loads(path.read_text(encoding="utf-8"), parse_float=Fraction)
    thresholds = data["thresholds"]
    version = data["formula_version"]
    dti = Fraction(thresholds["dti"])
    savings = Fraction(thresholds["savings_rate"])
    emergency = Fraction(thresholds["emergency_months"])
    green, yellow = thresholds["green_score"], thresholds["yellow_score"]
    weights = tuple(Fraction(data["weights"][name]) for name in
                    ("dti", "savings_rate", "emergency_months"))
    if (not isinstance(version, str) or not 1 <= len(version.strip()) <= 64
            or not 0 <= dti < 1 or not 0 < savings <= 1 or emergency <= 0
            or type(green) is not int or type(yellow) is not int
            or not 0 < yellow < green <= 100
            or any(weight < 0 for weight in weights) or not sum(weights)):
        raise ValueError("invalid financial health formula")
    return Formula(version, dti, savings, emergency, green, yellow, weights)


FORMULA = load_formula()
