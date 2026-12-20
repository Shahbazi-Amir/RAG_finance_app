"""Live progress, one weekly recommendation and durable check-in receipts."""

from datetime import timedelta
from hashlib import sha256
import json
from uuid import uuid4

from psycopg.types.json import Jsonb

from src.phase4.assessments.personalization import preferences
from src.phase4.coaching.positioning import positioning
from src.phase4.coaching.roadmap import load_evidence, lock_owner, refresh_roadmap
from src.phase4.domain.ladder import LADDER

STEPS = {stage["id"]: index for index, stage in enumerate(LADDER["stages"])}
WEEK = timedelta(days=7)


def difference(current, previous):
    return round(current - previous, 6) if current is not None and previous is not None else None


def next_action(roadmap, open_actions):
    action_ids = {action["id"] for action in open_actions}

    def eligible(item):
        return item["status"] == "active" and (
            item["linked_action_id"] is None or item["linked_action_id"] in action_ids
        )

    def roadmap_action(item):
        return {"kind": "roadmap", "title": item["title"], "roadmap_item_id": str(item["id"]),
                "action_id": item["linked_action_id"]}

    emergency = next((item for item in roadmap["emergency"] if eligible(item)), None)
    if emergency:
        return roadmap_action(emergency)
    if open_actions:
        priority = {"high": 0, "medium": 1, "low": 2}
        task = min(open_actions, key=lambda row: (priority[row["priority"]], row["updated_at"], row["id"]))
        return {"kind": "action", "title": task["title"], "action_id": task["id"], "roadmap_item_id": None}
    for bucket in ("medium_term", "learning", "long_term"):
        item = next((item for item in roadmap[bucket] if eligible(item)), None)
        if item:
            return roadmap_action(item)
    return None


def _changed_since_assessment(conn, owner, evidence, submitted):
    if not submitted or not evidence.snapshot or evidence.snapshot["created_at"] <= submitted:
        return False
    baseline = conn.execute(
        """SELECT computed_metrics FROM coach_l1.financial_snapshots
           WHERE owner_id=%s AND created_at<=%s ORDER BY id DESC LIMIT 1""", (owner, submitted),
    ).fetchone()
    if baseline is None:
        return True
    metrics = baseline["computed_metrics"]
    return any(abs(difference(evidence.metrics.get(key), metrics.get(key)) or 0) >= limit
               for key, limit in (("score", 10), ("emergency_coverage_months", 1), ("dti", 0.1)))


def _live(conn, owner, evidence, roadmap, previous, now):
    metrics = evidence.metrics
    open_actions = [row for row in evidence.actions if not row["is_completed"]]
    state = {
        "health_score": metrics.get("score"),
        "competency_step": evidence.position.current_id,
        "emergency_months": metrics.get("emergency_coverage_months"),
        "debt_ratio": metrics.get("dti"),
        "completed_actions_count": len(evidence.actions) - len(open_actions),
        "open_actions_count": len(open_actions),
    }
    delta = {f"{key}_delta": difference(state[key], previous.get(key))
             for key in ("emergency_months", "debt_ratio", "completed_actions_count", "open_actions_count")}
    delta["score_delta"] = difference(state["health_score"], previous.get("health_score"))
    delta["competency_step_delta"] = difference(STEPS.get(state["competency_step"]),
                                                STEPS.get(previous.get("competency_step")))
    delta["previous_competency_step"] = previous.get("competency_step")
    submitted = evidence.attempt["submitted_at"] if evidence.attempt else None
    previous_receipt = previous.get("receipt_json", {})
    assessment_at = submitted.isoformat() if submitted else None
    still_due = (previous_receipt.get("assessment_at") == assessment_at
                 and previous_receipt.get("reassessment_due", False))
    changed_since_assessment = _changed_since_assessment(conn, owner, evidence, submitted)
    stalled = sorted((row for row in open_actions if now - row["updated_at"] >= WEEK),
                     key=lambda row: (row["updated_at"], row["id"]))
    return {
        **state,
        "progress_delta": delta,
        "stalled_actions": [{**row, "created_at": row["created_at"].isoformat(),
                             "updated_at": row["updated_at"].isoformat()} for row in stalled],
        "next_best_action": next_action(roadmap, open_actions),
        **positioning(conn, owner, evidence),
        "reassessment_due": not submitted or now - submitted > timedelta(days=30)
        or changed_since_assessment or still_due,
        "assessment_at": assessment_at,
        "summary_text": f"اقدام‌های انجام‌شده: {state['completed_actions_count']}، "
                        f"باز: {len(open_actions)}، راکد: {len(stalled)}.",
    }


def _checkin(conn, owner, *, record, include_roadmap=False):
    lock_owner(conn, owner)
    evidence = load_evidence(conn, owner)
    roadmap = refresh_roadmap(conn, owner, evidence=evidence)
    previous = conn.execute(
        """SELECT * FROM coach_l1.coaching_checkins
           WHERE owner_id=%s ORDER BY created_at DESC,id DESC LIMIT 1""", (owner,),
    ).fetchone() or {}
    now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    live = _live(conn, owner, evidence, roadmap, previous, now)
    if not record:
        return {**live, "id": None, "created_at": None,
                **({"roadmap": roadmap} if include_roadmap else {})}
    # A retry with the same evidence in the same week replays its original delta.
    # A changed profile or action state can be checked in immediately.
    signature = [evidence.snapshot["id"] if evidence.snapshot else None, evidence.memory["revision"],
                 live["assessment_at"], [(row["id"], row["updated_at"].isoformat()) for row in evidence.actions],
                 live["next_best_action"], live["missing_signals"],
                 [row["id"] for row in live["stalled_actions"]], live["reassessment_due"]]
    key = sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()
    if previous.get("evidence_key") == key and now - previous["created_at"] < WEEK:
        return {**previous["receipt_json"], "id": previous["id"], "created_at": previous["created_at"]}
    ident = uuid4()
    conn.execute(
        """INSERT INTO coach_l1.coaching_checkins
           (id,owner_id,health_score,competency_step,emergency_months,debt_ratio,
            completed_actions_count,open_actions_count,score_delta,next_best_action_json,
            missing_signals_json,summary_text,receipt_json,evidence_key,created_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (ident, owner, live["health_score"], live["competency_step"], live["emergency_months"],
         live["debt_ratio"], live["completed_actions_count"], live["open_actions_count"],
         live["progress_delta"]["score_delta"], Jsonb(live["next_best_action"]),
         Jsonb(live["missing_signals"]), live["summary_text"], Jsonb(live), key, now),
    )
    return {**live, "id": ident, "created_at": now}


def get_checkin(conn, owner):
    return _checkin(conn, owner, record=False)


def record_checkin(conn, owner):
    return _checkin(conn, owner, record=True)


def build_coaching_brief(conn, owner_id, *, include_owner_cards=False, respect_preference=True):
    """Keep the default LLM projection coarse and allow private UI to use the same snapshot."""
    if respect_preference and not preferences(conn, owner_id)["profile_enabled"]:
        return None
    checkin = _checkin(conn, owner_id, record=False, include_roadmap=include_owner_cards)
    roadmap = checkin.pop("roadmap", None)
    action = checkin["next_best_action"]
    return {
        **({"roadmap": roadmap, "checkin": checkin} if include_owner_cards else {}),
        "competency_step": checkin["competency_step"],
        "progress_delta": checkin["progress_delta"],
        "summary_text": checkin["summary_text"],
        "next_best_action_kind": action["kind"] if action else None,
        "missing_signals": checkin["missing_signals"],
        "next_positioning_question": checkin["next_positioning_question"],
        "reassessment_due": checkin["reassessment_due"],
    }
