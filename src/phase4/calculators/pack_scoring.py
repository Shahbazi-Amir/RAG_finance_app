"""Deterministic assessment results keyed to the submitted version."""

from src.phase4.calculators.assessment import score_assessment
from src.phase4.domain.ladder import LADDER, assess_ladder


def score_pack(version, answers, snapshot=None):
    questions = version["questions_json"]
    renderer = version["renderer_type"]
    config = version["scoring_config_json"]
    if any(question["id"] not in answers for question in questions):
        raise ValueError("همهٔ سؤالات باید پاسخ داده شوند.")
    if renderer == "standard_likert" and config.get("weights"):
        if config.get("choice_points") is None or "blueprint" in config:
            return score_assessment(answers, config)
        points = config["choice_points"]
        weighted = sum(config["weights"][key] * points[key][value] for key, value in answers.items())
        maximum = sum(config["weights"][key] * max(values.values()) for key, values in points.items())
        score = round(100 * weighted / maximum)
        status = "سبز" if score >= config["green_score"] else "زرد" if score >= config["yellow_score"] else "قرمز"
        return {"score": score, "status": status}
    if renderer == "ladder_5":
        question = questions[0]
        selected = answers[question["id"]]
        position = assess_ladder(snapshot, None) if snapshot else None
        system_stage = next(
            (index for index, stage in enumerate(LADDER["stages"], 1)
             if position and stage["id"] == position.current_id), None
        )
        return {
            "selected_stage": int(selected), "selected_title": question["choices"][selected],
            "system_stage": system_stage, "system_title": position.current_title if position else None,
            "stage_difference": int(selected) - system_stage if system_stage is not None else None,
        }
    if renderer == "allocation_band":
        total = sum(question["points"][answers[question["id"]]] for question in questions)
        band = next(band for band in config["bands"] if band["min"] <= total <= band["max"])
        return {"total": total, "allocation": band}
    if renderer == "standard_likert":
        return {"score": round(sum(map(int, answers.values())) * 20 / len(questions), 2)}
    axes = []
    groups = {}
    for question in questions:
        key = question["id"]
        score = int(answers[key])
        label = key if renderer == "radar_24" else question["text"]
        domain = question.get("group", label)
        axes.append({"id": key, "label": label, "domain": domain, "score": score})
        groups.setdefault(domain, []).append(score)
    averages = {label: sum(scores) / len(scores) for label, scores in groups.items()}
    return {
        "axes": axes, "max": 5 if renderer == "radar_24" else 100,
        "domains": [{"label": label, "score": round(score, 2)} for label, score in averages.items()],
        "strongest": [label for label, score in averages.items() if score == max(averages.values())],
        "weakest": [label for label, score in averages.items() if score == min(averages.values())],
    }
