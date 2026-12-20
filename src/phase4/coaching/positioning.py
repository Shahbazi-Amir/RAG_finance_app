"""Fixed questions ordered by the impact of the missing evidence."""

QUESTIONS = {
    "financial_snapshot": "برای اینکه از عددهای واقعی شروع کنیم، حدود درآمد ماهانه‌تان چقدر است؟",
    "debt_details": "اگر موافقید، نزدیک‌ترین قسطتان چه مبلغ و سررسیدی دارد؟",
    "qualitative_goal": "دوست دارید اول روی کدام دغدغه یا هدف مالی کار کنیم؟",
    "base_assessment": "مایلید با آزمون کوتاه سلامت مالی، نقطهٔ شروع را مشخص کنیم؟",
}


def positioning(conn, owner, evidence):
    missing = []
    if evidence.snapshot is None:
        missing.append("financial_snapshot")
    elif evidence.high_debt:
        debt = conn.execute(
            """SELECT jsonb_array_length(debts_json) > 0 AS has_details
               FROM coach_l1.financial_snapshots WHERE owner_id=%s AND id=%s""",
            (owner, evidence.snapshot["id"]),
        ).fetchone()
        if not debt["has_details"]:
            missing.append("debt_details")
    if not (evidence.memory["primary_concern"] or evidence.memory["goals_json"]):
        missing.append("qualitative_goal")
    if evidence.attempt is None:
        missing.append("base_assessment")
    return {"missing_signals": missing,
            "next_positioning_question": QUESTIONS[missing[0]] if missing else None}
