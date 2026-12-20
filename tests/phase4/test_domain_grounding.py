from copy import deepcopy
import json
from pathlib import Path
import re
from unittest.mock import Mock

import pytest

from src.phase4.actions.service import create_actions
from src.phase4.assessments.context import load_chat_context
from src.phase4.calculators.assessment import score_assessment
from src.phase4.domain.ladder import assess_ladder, stage_actions
from src.phase4.domain.validator import load_configuration, validate_configuration


TAXONOMY, LADDER, QUIZ = load_configuration()
RULES = QUIZ["scoring_rules_json"]
ROOT = Path(__file__).resolve().parents[2]


def test_frozen_evidence_is_linked_to_real_curriculum_and_publish_sql():
    assert TAXONOMY["taxonomy_version"] == "taxonomy_v1"
    assert TAXONOMY["competency_model_version"] == "competency_prerequisite_v1"
    assert TAXONOMY["evidence"]["ladder"]["locator"] == "درس ۲: پلکان توانمندی مالی"
    assert TAXONOMY["evidence"]["debt"]["locator"] == "کاربرگ 4: نقشه بدهکاری من"
    assert TAXONOMY["sources"]["adult"]["direct_author"] == "کمیل رودی"
    assert TAXONOMY["sources"]["trainer"]["direct_author"] is None
    assert RULES["provenance"]["scientific_review"] == "pending"
    assert len(QUIZ["questions_json"]) == 15
    path = ROOT / "infra/postgres/migrations/022_domain_assessment.up.sql"
    code, title, questions, rules = re.findall(r"\$domain\$(.*?)\$domain\$", path.read_text(), re.S)
    assert (code, title) == (QUIZ["version_code"], QUIZ["title"])
    assert json.loads(questions) == QUIZ["questions_json"]
    assert json.loads(rules) == RULES
    assert "FORCE ROW LEVEL SECURITY" in path.read_text()
    down = path.with_name("022_domain_assessment.down.sql").read_text()
    assert "SET is_active = false" in down and "sample-fa-1" in down and "DELETE" not in down


@pytest.mark.parametrize("corruption", ["placeholder", "evidence", "competency", "dimension", "stage", "choice", "cycle"])
def test_validator_rejects_placeholder_and_invalid_references(corruption):
    taxonomy, ladder, quiz = deepcopy((TAXONOMY, LADDER, QUIZ))
    rules = quiz["scoring_rules_json"]
    if corruption == "placeholder":
        quiz["questions_json"][0]["text"] = "DUMMY_VALUE"
    if corruption == "evidence":
        ladder["stages"][0]["actions"][0]["evidence"] = "unlinked-chapter"
    if corruption == "competency":
        rules["blueprint"]["debt-map"]["competency"] = "FLF-C01"
    if corruption == "dimension":
        rules["blueprint"]["debt-map"]["dimension"] = "work"
    if corruption == "stage":
        ladder["stages"][1]["prerequisites"] = ["balance"]
    if corruption == "choice":
        rules["choice_points"]["debt-map"]["d"] = 2
    if corruption == "cycle":
        original = taxonomy["recommended_progression"][0]
        taxonomy["recommended_progression"].append({**original, "from": original["to"], "to": original["from"]})
    with pytest.raises(ValueError):
        validate_configuration(taxonomy, ladder, quiz)


def _answers(highest=True):
    choose = max if highest else min
    return {ident: choose(points, key=points.get) for ident, points in RULES["choice_points"].items()}


def test_quiz_is_deterministic_multidimensional_and_keeps_legacy_shape():
    answers = _answers()
    result = score_assessment(answers, RULES)
    assert result["score"] == 100
    assert result["status"] == "سبز"
    assert result["dimension_scores"] == dict.fromkeys(TAXONOMY["dimensions"], 100)
    assert result["observations"] == {
        "cashflow": "surplus", "rollover": False, "reserve_band": "three_plus", "goal_capacity": True,
    }
    answers["debt-map"] = "a"
    assert score_assessment(answers, RULES)["dimension_scores"]["debt"] == 67
    assert score_assessment(_answers(False), RULES)["score"] == 0
    assert score_assessment({"q": "mid"}, {"weights": {"q": 1}, "points": {"mid": 1, "high": 2},
                                          "green_score": 80, "yellow_score": 50}) == {
        "score": 50, "status": "زرد",
    }


def _snapshot(income, dti, rate, months):
    return {"owner_id": "private-owner", "monthly_income_toman": income, "computed_metrics": {
        "dti": dti, "savings_rate": rate, "emergency_coverage_months": months, "status": "زرد", "gaps": {},
    }}


@pytest.mark.parametrize("values,result,stage,next_title", [
    ((0, None, None, 0), {}, "inability", "تقلّای مالی"),
    ((10, .45, -.1, 0), {}, "struggle", "تعادل مالی"),
    ((10, .35, 0, 2.99), {}, "balance", "تاب‌آوری مالی"),
    ((10, .1, .2, 3), {}, "resilience", "رفاه مالی"),
    ((10, .1, .2, 3), {"observations": {"goal_capacity": True}}, "wellbeing", None),
])
def test_each_stage_drives_three_distinct_actions(values, result, stage, next_title):
    snapshot = _snapshot(*values)
    position = assess_ladder(snapshot, result)
    assert (position.current_id, position.next_title) == (stage, next_title)
    tasks = stage_actions(position)
    assert len(tasks) == 3
    assert len({task["id"] for task in tasks}) == 3

    inserted = []
    def execute(query, params):
        if "FROM coach_l1.financial_snapshots" in query:
            return Mock(fetchone=lambda: snapshot)
        if "FROM coach_l1.assessment_attempts" in query:
            return Mock(fetchone=lambda: {"computed_result_json": result} if result else None)
        if query.startswith("INSERT"):
            inserted.append((params[2], params[-1]))
            return Mock(fetchone=lambda: None)
        return Mock(fetchall=lambda: inserted)

    conn = Mock()
    conn.execute.side_effect = execute
    assert create_actions(conn, "private-owner", {"generate": True}) == [
        (task["title"], task["id"]) for task in tasks
    ]


def test_private_context_includes_stage_and_next_goal_without_values_or_ids():
    result = score_assessment(_answers(), RULES)
    conn = Mock()
    conn.execute.side_effect = [
        Mock(fetchone=lambda: _snapshot(12_345_678, .1, .1, 3)),
        Mock(fetchone=lambda: {"computed_result_json": result}),
        Mock(fetchone=lambda: None),
    ]
    text = load_chat_context(conn, "private-owner")
    assert "تاب‌آوری مالی" in text
    assert "پس‌انداز هدفمند و سنجش قدرت خرید هدف" in text
    assert "توانمندی مالی" in text
    assert "financial-capability" not in text and "private-owner" not in text and "12345678" not in text
    assert all(call.args[1] == ("private-owner",) for call in conn.execute.call_args_list)
    assert assess_ladder(None, {"score": 100}).current_title is None

def test_quiz_observations_can_identify_resilience_without_claiming_a_measured_savings_rate():
    result = score_assessment(_answers(), RULES)
    assert assess_ladder(None, result).current_id == "resilience"
    result["observations"].update(cashflow="deficit", rollover=True)
    assert assess_ladder(_snapshot(10, .45, -.1, 0), result).current_id == "inability"
