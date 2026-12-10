"""Deterministic scoring against the rules of the published assessment version."""

from fractions import Fraction


def score_assessment(answers, rules):
    weights = rules["weights"]
    points = rules["points"]
    if answers.keys() != weights.keys():
        raise ValueError("all questions must be answered")
    maximum = sum(weights.values()) * max(points.values())
    earned = sum(weights[question] * points[choice] for question, choice in answers.items())
    score = round(Fraction(100 * earned, maximum))
    if score >= rules["green_score"]:
        status = "سبز"
    elif score >= rules["yellow_score"]:
        status = "زرد"
    else:
        status = "قرمز"
    return {"score": score, "status": status}
