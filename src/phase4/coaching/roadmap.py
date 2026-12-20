"""Deterministic, owner-scoped coaching priorities and action promotion."""

from dataclasses import dataclass
from uuid import uuid4

from src.phase4.actions.service import keyed_action, list_actions
from src.phase4.assessments.context import latest_base_assessment
from src.phase4.assessments.learning import _assessment as latest_learning_assessment
from src.phase4.assessments.personalization import educational_path
from src.phase4.assessments.worksheets import TYPES
from src.phase4.calculators.config import FORMULA
from src.phase4.calculators.health import monthly_surplus
from src.phase4.domain.ladder import LadderPosition, assess_ladder
from src.phase4.profile.memory import get_memory
from src.phase4.profile.service import latest_snapshot

RULE_VERSION = "g2-v1"
HORIZONS = {
    "emergency": "۰ تا ۳۰ روز",
    "medium_term": "۱ تا ۶ ماه",
    "long_term": "بیش از ۶ ماه",
    "learning": "مسیر آموزشی متصل",
}
ITEM_COLUMNS = """id, item_key, bucket, title, rationale, priority_rank, status, horizon_label,
    linked_action_id, linked_course_code, linked_lesson_code, linked_worksheet_code,
    source_goal_ref, rule_version, created_at, updated_at"""
WORKSHEETS = {
    "cash": "purchase_filter", "saving": "investment_charter",
    "risk": "risk_insurance_checklist", "choices": "purchase_filter",
    "foundations": "money_beliefs",
}
ACTION_CATEGORIES = {
    "cash-deficit": "budget", "high-debt": "debt", "safe-debt": "debt",
    "reserve": "emergency", "invest": "savings",
}


class RoadmapItemNotFound(Exception):
    """The coaching item is unavailable to this owner."""


@dataclass(frozen=True)
class Evidence:
    snapshot: dict | None
    memory: dict
    attempt: dict | None
    actions: list[dict]
    position: LadderPosition

    @property
    def metrics(self):
        return self.snapshot["computed_metrics"] if self.snapshot else {}

    @property
    def surplus(self):
        if self.snapshot is None:
            return None
        return monthly_surplus(self.snapshot["monthly_income_toman"],
                               self.snapshot["monthly_expenses_toman"],
                               self.snapshot["monthly_installments_toman"])

    @property
    def high_debt(self):
        return self.metrics.get("gaps", {}).get("installment_reduction_toman", 0) > 0


def lock_owner(conn, owner):
    # Shares serialization with snapshot and qualitative profile writes.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,25))", (owner,))


def load_evidence(conn, owner):
    snapshot = latest_snapshot(conn, owner)
    memory = get_memory(conn, owner)
    attempt = latest_base_assessment(conn, owner)
    position = assess_ladder(snapshot, attempt["computed_result_json"] if attempt else None)
    return Evidence(snapshot, memory, attempt, list_actions(conn, owner), position)


def priorities(conn, owner, evidence):
    items = {}

    def add(key, bucket, rank, title, rationale, *, goal=None, course=None, lesson=None):
        worksheet = WORKSHEETS.get(lesson)
        items[key] = (bucket, title, rationale, rank, HORIZONS[bucket], course, lesson,
                      worksheet if worksheet in TYPES else None, goal, RULE_VERSION)

    preferred = []
    months = evidence.metrics.get("emergency_coverage_months")
    dti = evidence.metrics.get("dti")
    if evidence.snapshot is None:
        add("profile", "emergency", 1, "تصویر مالی ماه را ثبت کنید",
            "درآمد، هزینه، قسط و ذخیرهٔ نقدی مبنای تعیین اولویت‌ها هستند.")
        preferred.append(("foundations", "برای ثبت تصویر مالی و تعیین هدف"))
    else:
        if evidence.surplus < 0:
            add("cash-deficit", "emergency", 1, "یک هزینهٔ قابل کاهش این هفته را مشخص کنید",
                "درآمد ثبت‌شده هزینه‌ها و اقساط ماهانه را پوشش نمی‌دهد.")
            preferred.append(("cash", "برای جبران کسری جریان نقد"))
        if evidence.high_debt:
            add("high-debt", "emergency", 2, "اقساط و نزدیک‌ترین سررسید را فهرست کنید",
                "فشار اقساط بالاست. پیش از پذیرش تعهد تازه، پرداخت‌های ضروری را مرور کنید.")
            preferred.append(("debt", "برای مرور فشار اقساط"))
        if months is not None and months < 3:
            add("reserve", "medium_term", 10, "انتقال منظم به صندوق اضطراری را برنامه‌ریزی کنید",
                "پوشش فعلی کمتر از سه ماه خروجی ماهانه است.")
            preferred.append(("reserve", "برای تکمیل پوشش صندوق اضطراری"))
        if evidence.high_debt or dti is not None and dti >= float(FORMULA.dti):
            add("safe-debt", "medium_term", 11, "یک مسیر برای کاهش سهم اقساط از درآمد تعیین کنید",
                "نسبت اقساط باید به زیر آستانهٔ امن برسد.")
        if months is not None and months >= 3 and evidence.surplus > 0 and not evidence.high_debt:
            add("invest", "long_term", 20, "مبلغ قابل تخصیص برای سرمایه‌گذاری منظم را تعیین کنید",
                "پوشش اضطراری سه‌ماهه و جریان نقد مثبت، بررسی برنامهٔ منظم را ممکن می‌کنند.")
    for goal in evidence.memory["goals_json"]:
        if goal["horizon"] in ("medium", "long"):
            medium = goal["horizon"] == "medium"
            add("goal:" + goal["id"], "medium_term" if medium else "long_term", 12 if medium else 21,
                goal["title"], "برای این هدف ثبت‌شده، یک گام و موعد قابل پیگیری تعیین کنید.", goal=goal["id"])
    if evidence.position.current_id and evidence.position.next_title:
        add(f"ladder:{evidence.position.current_id}", "long_term", 22,
            "معیار پلهٔ بعدی توانمندی مالی را مرور کنید", f"پلهٔ بعدی «{evidence.position.next_title}» است.")
    assessment = latest_learning_assessment(conn, owner)
    if "invest" in items and not assessment:
        preferred.append(("saving", "برای تدوین برنامهٔ پس‌انداز و سرمایه‌گذاری"))
    result = assessment["result"] if assessment else None
    path = educational_path(conn, owner, evidence.snapshot, None, result, preferred=preferred)
    if path:
        add(f"lesson:{path['course']}:{path['lesson']}", "learning", 30, path["title"],
            path["reason"], course=path["course"], lesson=path["lesson"])
    return items


def refresh_roadmap(conn, owner, *, evidence=None):
    lock_owner(conn, owner)
    items = priorities(conn, owner, evidence or load_evidence(conn, owner))
    conn.execute(
        """UPDATE coach_l1.coaching_roadmap_items SET is_current=false, updated_at=clock_timestamp()
           WHERE owner_id=%s AND is_current AND NOT (item_key = ANY(%s::text[]))""",
        (owner, list(items)),
    )
    fields = ("bucket", "title", "rationale", "priority_rank", "horizon_label", "linked_course_code",
              "linked_lesson_code", "linked_worksheet_code", "source_goal_ref", "rule_version")
    columns = ", ".join(fields)
    updates = ", ".join(f"{field}=EXCLUDED.{field}" for field in fields)
    qualified = ", ".join(f"item.{field}" for field in fields)
    incoming = ", ".join(f"EXCLUDED.{field}" for field in fields)
    for key, values in items.items():
        conn.execute(
            f"""INSERT INTO coach_l1.coaching_roadmap_items AS item (id, owner_id, item_key, {columns})
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (owner_id,item_key) DO UPDATE SET {updates}, is_current=true,
                    updated_at=clock_timestamp()
                WHERE NOT item.is_current OR ROW({qualified}) IS DISTINCT FROM ROW({incoming})""",
            (uuid4(), owner, key, *values),
        )
    rows = conn.execute(
        f"""SELECT {ITEM_COLUMNS} FROM coach_l1.coaching_roadmap_items
            WHERE owner_id=%s AND is_current ORDER BY priority_rank,item_key""", (owner,),
    ).fetchall()
    roadmap = {bucket: [] for bucket in HORIZONS}
    for row in rows:
        roadmap[row["bucket"]].append(row)
    return roadmap


def set_item_status(conn, owner, item_id, status):
    lock_owner(conn, owner)
    row = conn.execute(
        f"""UPDATE coach_l1.coaching_roadmap_items SET status=%s,
            updated_at=CASE WHEN status=%s THEN updated_at ELSE clock_timestamp() END
            WHERE owner_id=%s AND id=%s RETURNING {ITEM_COLUMNS}""",
        (status, status, owner, item_id),
    ).fetchone()
    if row is None:
        raise RoadmapItemNotFound()
    return row


def promote_item_to_action(conn, owner, item_id):
    lock_owner(conn, owner)
    item = conn.execute(
        f"SELECT {ITEM_COLUMNS} FROM coach_l1.coaching_roadmap_items WHERE owner_id=%s AND id=%s",
        (owner, item_id),
    ).fetchone()
    if item is None:
        raise RoadmapItemNotFound()
    action = keyed_action(conn, owner, item["title"], f"coaching:{item['item_key']}",
                          ACTION_CATEGORIES.get(item["item_key"], "planning"),
                          "high" if item["bucket"] == "emergency" else "medium", "suggestion")
    if item["linked_action_id"] != action["id"]:
        conn.execute(
            """UPDATE coach_l1.coaching_roadmap_items SET linked_action_id=%s, updated_at=clock_timestamp()
               WHERE owner_id=%s AND id=%s""", (action["id"], owner, item_id),
        )
    return action
