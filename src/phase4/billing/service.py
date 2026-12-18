"""Authenticated plan catalog, atomic usage and idempotent payment lifecycle."""

import json
import os
from uuid import UUID, uuid5, NAMESPACE_URL

from .gateway import SandboxGateway, configured_gateway, GatewayUnavailable


class BillingError(ValueError):
    def __init__(self, status, code, details=None):
        self.status = status
        self.code = code
        self.details = details or {}


class PlanQuotaExceeded(BillingError):
    def __init__(self, details):
        super().__init__(429, "PLAN_QUOTA_EXCEEDED", details)


def result(cursor):
    row = cursor.fetchone()
    value = row["result"] if isinstance(row, dict) else row[0]
    if value is None:
        raise BillingError(404, "NOT_FOUND")
    if isinstance(value, dict) and "error" in value:
        code = value["error"]
        if code == "quota_exceeded":
            raise PlanQuotaExceeded({key: val for key, val in value.items() if key != "error"})
        raise BillingError({"forbidden": 403, "conflict": 409}.get(code, 422), code.upper())
    return value


def state(conn, operation="current", payload=None):
    mode = "gateway" if os.getenv("PHASE4_PAYMENT_MERCHANT_CODE") else "sandbox"
    return result(conn.execute("SELECT coach_l1.billing_state(%s,%s::jsonb) AS result",
                               (operation, json.dumps({**(payload or {}), "mode": mode}, ensure_ascii=False))))


def _amounts(questions, tokens):
    if any(type(value) is not int or not 0 <= value <= 1_000_000_000 for value in (questions, tokens)):
        raise ValueError("Invalid usage counts")
    return {"questions": questions, "tokens": tokens}


def check_usage(conn, questions=0, tokens=0):
    return state(conn, "check", _amounts(questions, tokens))


def consume_usage(conn, key, questions=0, tokens=0):
    if not isinstance(key, str) or not 1 <= len(key) <= 128 or "\x00" in key or questions == tokens == 0:
        raise ValueError("Invalid usage event")
    return state(conn, "consume", {"key": key, **_amounts(questions, tokens)})


def reserve_chat_question(conn, message_id):
    """Use only on the real dispatch path, after the legacy replay check."""
    available = conn.execute("SELECT to_regprocedure('coach_l1.billing_state(text,jsonb)') IS NOT NULL AS ready").fetchone()
    if not available["ready"]:
        return False
    # The generation budget is not exposed by the frozen runner. Check that
    # there is token capacity without making up a provider token count.
    check_usage(conn, tokens=1)
    consume_usage(conn, "chat-question:" + str(message_id), questions=1)
    return True


def update_plan(conn, code, payload):
    if not isinstance(payload, dict) or not payload or not payload.keys() <= {"question_limit", "token_limit", "price_toman", "modules"}:
        raise ValueError("Invalid plan update")
    if code not in ("basic", "education", "consultation", "professional", "organization"):
        raise ValueError("Invalid plan")
    for field in ("question_limit", "token_limit", "price_toman"):
        if field in payload:
            value = payload[field]
            maximum = 1_000_000_000_000 if field == "price_toman" else 1_000_000_000
            if type(value) is not int or not 0 <= value <= maximum:
                raise ValueError("Invalid plan limit")
    if "price_toman" in payload and (payload["price_toman"] == 0) != (code == "basic"):
        raise ValueError("Invalid plan price")
    if "modules" in payload:
        modules = payload["modules"]
        if not isinstance(modules, list) or not all(isinstance(item, str) and item in {
            "chat", "profile", "learning", "assessments", "actions", "consultation", "documents", "ledger", "organization",
        } for item in modules) or len(modules) != len(set(modules)):
            raise ValueError("Invalid modules")
    return state(conn, "admin_update", {**payload, "code": code})


def _payment(conn, operation, order_id=None, payload=None):
    return result(conn.execute("SELECT coach_l1.billing_payment(%s,%s::uuid,%s::jsonb) AS result",
                               (operation, order_id, json.dumps(payload or {}))))


def list_orders(conn):
    return _payment(conn, "list")


def start_payment(conn, owner, payload, gateway=None):
    if not isinstance(payload, dict) or set(payload) != {"request_key", "plan_code"} or not isinstance(payload["request_key"], str):
        raise ValueError("Invalid payment request")
    request_key = str(UUID(payload["request_key"]))
    if payload["plan_code"] not in ("education", "consultation", "professional", "organization"):
        raise ValueError("Invalid plan")
    adapter = gateway or configured_gateway()
    order_id = str(uuid5(NAMESPACE_URL, "phase4-payment:" + owner + ":" + request_key))
    order = _payment(conn, "start", order_id, {**payload, "request_key": request_key, "mode": adapter.mode})
    if order["status"] != "pending" or order["authority"] is not None:
        return order
    if order["mode"] != adapter.mode:
        raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
    checkout = adapter.start(order)
    return _payment(conn, "attach", order["id"], {"authority": checkout.authority, "checkout_url": checkout.checkout_url})


def verify_payment(conn, order_id, payload, gateway=None):
    if (not isinstance(payload, dict) or not {"authority"} <= payload.keys() <= {"authority", "outcome"}
            or not isinstance(payload["authority"], str) or not 1 <= len(payload["authority"]) <= 256
            or payload.get("outcome", "verified") not in ("verified", "failed", "cancelled")):
        raise ValueError("Invalid callback")
    order_id = str(UUID(order_id))
    order = _payment(conn, "get", order_id)
    if order["authority"] is None or order["authority"] != payload["authority"]:
        raise BillingError(422, "INVALID_CALLBACK")
    if order["status"] != "pending":
        return order
    adapter = gateway or (SandboxGateway() if order["mode"] == "sandbox" else configured_gateway())
    if adapter.mode != order["mode"]:
        raise GatewayUnavailable("PAYMENT_GATEWAY_UNAVAILABLE")
    verified = adapter.verify(order, payload["authority"], payload.get("outcome", "verified"))
    return _payment(conn, "finish", order_id, {"authority": payload["authority"], "status": verified.status,
                                              "reference": verified.reference})


def observed_token_count(store, binding, message_id):
    """Read the exact provider-reported usage from the existing private result store.

    Cache hits and unavailable provider totals are not billed as fresh tokens.
    """
    import sqlite3
    from contextlib import closing
    from pathlib import Path

    if store is None or not getattr(store, "path", None):
        return None
    with closing(sqlite3.connect(Path(store.path).resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
        row = conn.execute("""SELECT metadata FROM answers
            WHERE owner=? AND conversation=? AND message=? AND attempt=?""",
                           (binding.owner_user_id, binding.resolved_conversation_id, message_id, binding.attempt_id)).fetchone()
    if not row:
        return None
    metadata = json.loads(row[0])
    if not isinstance(metadata, dict):
        return None
    usage = metadata.get("usage")
    if metadata.get("cache_hit") or not isinstance(usage, dict):
        return None
    total = usage.get("total_tokens")
    if type(total) is int and 0 <= total <= 1_000_000_000:
        return total
    prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if all(type(value) is int and value >= 0 for value in (prompt, completion)) and prompt + completion <= 1_000_000_000:
        return prompt + completion
    return None


def record_observed_tokens(conn, attempt_id, count):
    if count == 0:
        return
    # Actual cost can exceed the remaining allowance after generation.
    # Record that exact cost and block further admissions at the exhausted cap.
    return state(conn, "observe", {"key": "chat-tokens:" + str(attempt_id), **_amounts(0, count)})


def record_chat_completion(connect, admit, proof, store, binding, message_id):
    """Meter only trusted persisted producer usage in an admitted owner transaction."""
    import logging
    import sqlite3
    import psycopg

    try:
        count = observed_token_count(store, binding, message_id)
        if count:
            with connect("history") as conn, conn.transaction():
                if admit(conn, proof.session_ref, proof.owner_id, proof.epoch, proof.generation):
                    record_observed_tokens(conn, binding.attempt_id, count)
    except (psycopg.Error, sqlite3.Error, ValueError, OSError, RuntimeError):
        logging.getLogger(__name__).warning("PHASE4_USAGE_RECORD_UNAVAILABLE")
