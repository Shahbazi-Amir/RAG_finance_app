"""Owner-scoped support tickets and admin responses."""

import json
from uuid import UUID

from src.phase4.billing.service import result


def tickets(conn, operation, ticket_id=None, payload=None):
    payload = {} if payload is None else payload
    if not isinstance(payload, dict):
        raise ValueError("Invalid support request")
    if operation in ("create", "edit"):
        if set(payload) != {"subject", "category", "message"} or payload["category"] not in (
            "technical", "billing", "account", "content", "other",
        ):
            raise ValueError("Invalid ticket")
        for field, maximum in (("subject", 160), ("message", 4000)):
            text = payload[field]
            if not isinstance(text, str) or not 1 <= len(text.strip()) <= maximum or "\x00" in text:
                raise ValueError("Invalid ticket text")
        payload = {**payload, "subject": payload["subject"].strip(), "message": payload["message"].strip()}
    elif operation == "respond":
        if (set(payload) != {"status", "response"} or payload["status"] not in ("in_progress", "resolved")
                or not isinstance(payload["response"], str) or not 1 <= len(payload["response"].strip()) <= 4000
                or "\x00" in payload["response"]):
            raise ValueError("Invalid response")
    elif operation in ("list", "admin_list"):
        if not payload.keys() <= {"status", "offset"} or payload.get("status") not in (None, "open", "in_progress", "resolved"):
            raise ValueError("Invalid ticket filter")
        offset = int(payload.get("offset", 0))
        if not 0 <= offset <= 100000:
            raise ValueError("Invalid offset")
        payload = {**payload, "offset": offset}
    elif payload:
        raise ValueError("Unexpected ticket fields")
    if ticket_id is not None:
        ticket_id = str(UUID(ticket_id))
    return result(conn.execute("SELECT coach_l1.support_ticket(%s,%s::uuid,%s::jsonb) AS result",
                               (operation, ticket_id, json.dumps(payload, ensure_ascii=False))))
