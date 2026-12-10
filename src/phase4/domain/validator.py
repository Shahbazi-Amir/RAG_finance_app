"""Validate the operational curriculum, ladder, and published quiz as a unit."""

import json
from pathlib import Path
import re


_PHASE4 = Path(__file__).resolve().parents[1]
_PLACEHOLDER = re.compile(
    r"(?<![a-z0-9])(?:placeholder|dummy|todo|tbd|lorem ipsum|sample|mock|fixture)(?![a-z0-9])"
    r"|متن آزمایشی|درج شود|جای‌نگهدار", re.I,
)
_INDICATORS = {"has_income": "eq", "nonnegative_cashflow": "eq", "savings_rate": "gte", "dti": "lte",
               "rollover": "eq", "emergency_months": "gte", "goal_capacity": "eq"}
_ACTION_CATEGORIES = {"budget", "debt", "savings", "emergency", "planning"}


def _unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate configuration key")
    return result


def _load(path):
    def invalid_number(_):
        raise ValueError("nonfinite configuration number")

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs,
                      parse_constant=invalid_number)


def _require(condition, label):
    if not condition:
        raise ValueError(f"invalid domain configuration: {label}")


def _reject_placeholders(value):
    if isinstance(value, dict):
        for key, child in value.items():
            _reject_placeholders(key)
            _reject_placeholders(child)
    elif isinstance(value, list):
        for child in value:
            _reject_placeholders(child)
    elif isinstance(value, str):
        _require(bool(value.strip()) and not _PLACEHOLDER.search(value), "placeholder content")


def _refs(refs, registry, label):
    _require(bool(refs) and len(set(refs)) == len(refs) and set(refs) <= registry.keys(), label)


def _taxonomy(taxonomy):
    topics, nodes = taxonomy["topics"], taxonomy["curriculum_nodes"]
    sources, evidence = taxonomy["sources"], taxonomy["evidence"]
    competencies, dimensions = taxonomy["competencies"], taxonomy["dimensions"]
    _require(len(topics) == 7 and len(competencies) >= 24 and len(dimensions) == 5, "taxonomy coverage")
    for item in nodes.values():
        topic = item["top_level_topic_id"]
        parent = item["parent_id"]
        _require(topic in topics and (parent == topic or parent in nodes), "curriculum ancestry")
        visited = set()
        while parent in nodes:
            _require(parent not in visited and nodes[parent]["top_level_topic_id"] == topic, "curriculum cycle")
            visited.add(parent)
            parent = nodes[parent]["parent_id"]
        _require(parent == topic, "curriculum root")
    for term in taxonomy["context_dependent_terms"].values():
        _require(term["global_alias_allowed"] is False
                 and set(term["local_nodes"]) <= nodes.keys(), "context-bound terminology")
    for concept in taxonomy["concept_variants"].values():
        _require(concept["global_topic_alias"] is False, "local concept aliases")
    for competency in competencies.values():
        _refs([competency["topic_id"]], topics, "competency topic")
        _require(bool(competency["evidence"]), "competency evidence")
    _require(taxonomy["hard_prerequisites"] == [], "frozen hard prerequisites")
    seen_edges = set()
    for edge in taxonomy["recommended_progression"]:
        _refs([edge["from"], edge["to"]], competencies, "learning progression")
        pair = edge["from"], edge["to"]
        _require(pair not in seen_edges and edge["type"] == "RECOMMENDED_LEARNING_PROGRESSION"
                 and competencies[pair[0]]["topic_id"] == competencies[pair[1]]["topic_id"],
                 "learning progression type")
        seen_edges.add(pair)
    remaining = set(competencies)
    while remaining:
        roots = remaining - {target for parent, target in seen_edges if parent in remaining}
        _require(bool(roots), "learning progression cycle")
        remaining -= roots
    for source in sources.values():
        _require(set(source) == {"title", "filename", "direct_author", "editorial_supervision"}
                 and Path(source["filename"]).name == source["filename"] and source["filename"].endswith(".docx"),
                 "source attribution")
    for citation in evidence.values():
        _refs([citation["source"]], sources, "evidence source")
        _refs([citation["topic"]], topics, "evidence topic")
    for dimension in dimensions.values():
        _refs(dimension["competencies"], competencies, "dimension competencies")


def _ladder(ladder, taxonomy):
    _refs(ladder["evidence"], taxonomy["evidence"], "ladder evidence")
    stages = ladder["stages"]
    _require([stage["id"] for stage in stages] == [
        "inability", "struggle", "balance", "resilience", "wellbeing",
    ], "stage order")
    seen_actions = set()
    for index, stage in enumerate(stages):
        _require(stage["prerequisites"] == ([stages[index - 1]["id"]] if index else []), "stage prerequisites")
        _refs([stage["dimension"]], taxonomy["dimensions"], "stage dimension")
        _refs(stage["evidence"], taxonomy["evidence"], "stage evidence")
        _require(bool(stage["indicators"]) == bool(index), "stage indicator coverage")
        seen = set()
        for rule in stage["indicators"]:
            indicator = rule["indicator"]
            operator = rule["op"]
            target = rule["target"]
            _require(indicator not in seen and _INDICATORS.get(indicator) == operator,
                     "stage indicator")
            _require(type(target) is bool if operator == "eq" else
                     type(target) in (int, float) and 0 <= target <= (120 if indicator == "emergency_months" else 1),
                     "stage indicator target")
            _require(type(rule.get("optional", False)) is bool, "optional indicator")
            seen.add(indicator)
        _require(len(stage["actions"]) == 3, "stage action coverage")
        for task in stage["actions"]:
            _require(task["id"] not in seen_actions and task["category"] in _ACTION_CATEGORIES
                     and 1 <= len(task["title"]) <= 160, "stage action")
            _refs([task["evidence"]], taxonomy["evidence"], "action evidence")
            seen_actions.add(task["id"])


def _assessment(assessment, taxonomy):
    questions, rules = assessment["questions_json"], assessment["scoring_rules_json"]
    question_ids = {item["id"] for item in questions}
    _require(12 <= len(questions) <= 15 and len(question_ids) == len(questions), "question coverage")
    _require(all(rules[key].keys() == question_ids for key in ("weights", "choice_points", "blueprint")),
             "assessment rules coverage")
    _require(type(rules["yellow_score"]) is int and type(rules["green_score"]) is int
             and 0 < rules["yellow_score"] < rules["green_score"] <= 100, "assessment thresholds")
    dimensions = taxonomy["dimensions"]
    coverage = dict.fromkeys(dimensions, 0)
    for question in questions:
        ident = question["id"]
        blueprint = rules["blueprint"][ident]
        points = rules["choice_points"][ident]
        _require(len(question["choices"]) >= 3 and points.keys() == question["choices"].keys()
                 and len(set(question["choices"].values())) == len(points)
                 and all(type(value) is int and 0 <= value <= 2 for value in points.values())
                 and max(points.values()) == 2 and list(points.values()).count(2) == 1
                 and type(rules["weights"][ident]) is int and rules["weights"][ident] > 0, "question points")
        dimension = blueprint["dimension"]
        competency = blueprint["competency"]
        _refs([dimension], dimensions, "question dimension")
        _refs([competency], taxonomy["competencies"], "question competency")
        _require(competency in dimensions[dimension]["competencies"], "question competency dimension")
        _refs(blueprint["evidence"], taxonomy["evidence"], "question evidence")
        topic = taxonomy["competencies"][competency]["topic_id"]
        _require(topic in {taxonomy["evidence"][ref]["topic"] for ref in blueprint["evidence"]},
                 "question evidence topic")
        _require(blueprint["kind"] in ("scenario", "self_report")
                 and (blueprint["kind"] == "self_report" or set(points.values()) == {0, 2}), "question kind")
        coverage[dimension] += 1
    _require(all(count >= 2 for count in coverage.values()), "assessment dimension coverage")
    _require(set(rules["observations"]) == {"cashflow", "rollover", "reserve_band", "goal_capacity"},
             "assessment observations")
    for field, observation in rules["observations"].items():
        ident = observation["question"]
        values = observation["values"]
        _require(ident in question_ids and rules["blueprint"][ident]["kind"] == "self_report"
                 and values.keys() == rules["choice_points"][ident].keys(), "assessment observation coverage")
        if field in ("rollover", "goal_capacity"):
            _require(all(type(value) is bool for value in values.values()) and set(values.values()) == {False, True},
                     "assessment boolean observation")
        else:
            expected = {"deficit", "balanced", "surplus"} if field == "cashflow" else {
                "under_one", "one_to_three", "three_plus",
            }
            _require(set(values.values()) == expected, "assessment category observation")


def validate_configuration(taxonomy, ladder, assessment):
    """Raise ValueError for unsupported active content or broken cross-references."""
    try:
        for config in (taxonomy, ladder, assessment):
            _reject_placeholders(config)
        _taxonomy(taxonomy)
        _ladder(ladder, taxonomy)
        _assessment(assessment, taxonomy)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("invalid domain configuration shape") from exc


def load_configuration(root=_PHASE4):
    # The historical sample.json belongs to the immutable 019 version, outside the active bundle.
    taxonomy = _load(root / "domain/domain_taxonomy.json")
    ladder = _load(root / "domain/competency_ladder.json")
    assessment = _load(root / "assessments/financial_capability_v1.json")
    validate_configuration(taxonomy, ladder, assessment)
    return taxonomy, ladder, assessment


if __name__ == "__main__":
    load_configuration()
