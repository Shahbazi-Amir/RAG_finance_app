"""Deterministic scoring against the rules of the published assessment version."""

from fractions import Fraction


def score_assessment(answers, rules):
    weights = rules["weights"]
    if answers.keys() != weights.keys():
        raise ValueError("all questions must be answered")
    per_question = rules.get("choice_points")
    totals = {}
    earned = maximum = 0
    for question, choice in answers.items():
        points = per_question[question] if per_question is not None else rules["points"]
        if choice not in points:
            raise ValueError("invalid assessment choice")
        value = weights[question] * points[choice]
        possible = weights[question] * max(points.values())
        earned += value
        maximum += possible
        if per_question is not None:
            dimension = rules["blueprint"][question]["dimension"]
            previous_value, previous_possible = totals.get(dimension, (0, 0))
            totals[dimension] = (previous_value + value, previous_possible + possible)
    score = round(Fraction(100 * earned, maximum))
    if score >= rules["green_score"]:
        status = "سبز"
    elif score >= rules["yellow_score"]:
        status = "زرد"
    else:
        status = "قرمز"
    result = {"score": score, "status": status}
    if per_question is not None:
        result["dimension_scores"] = {key: round(Fraction(100 * value, possible))
                                      for key, (value, possible) in totals.items()}
        result["observations"] = {key: rule["values"][answers[rule["question"]]]
                                  for key, rule in rules["observations"].items()}
    return result
