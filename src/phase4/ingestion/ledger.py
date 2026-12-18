"""Private transaction ledger and owner-scoped import confirmation."""

from collections.abc import Mapping
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from uuid import UUID
from zoneinfo import ZoneInfo

from psycopg.errors import UniqueViolation

from src.phase4.calculators.currency import normalize_toman


TEHRAN = ZoneInfo("Asia/Tehran")
DIRECTIONS = ("income", "expense")
FIELDS = ("direction", "amount_toman", "category", "occurred_at", "description", "account")
_COLUMNS = "id, source, " + ", ".join(FIELDS)
_TABLE = "coach_l1.transaction_ledger"


class MissingTransaction(LookupError):
    pass


class LedgerConflict(ValueError):
    pass


def _text(value, maximum):
    if not isinstance(value, str) or len(value) > maximum or "\x00" in value:
        raise ValueError("Invalid transaction text")
    return " ".join(value.split())


def timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("Invalid transaction timestamp")
    parsed = datetime.fromisoformat(value)
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=TEHRAN)).astimezone(timezone.utc)


def transaction(data):
    if not isinstance(data, dict) or set(data) - set(FIELDS):
        raise ValueError("Invalid transaction fields")
    direction = data.get("direction")
    amount = normalize_toman(data.get("amount_toman"))
    if direction not in DIRECTIONS or amount <= 0:
        raise ValueError("Invalid direction or amount")
    return dict(zip(FIELDS, (
        direction, amount, _text(data.get("category", ""), 100) or "سایر",
        timestamp(data.get("occurred_at")).isoformat(),
        _text(data.get("description", ""), 250),
        _text(data["account"] if data.get("account") is not None else "", 120) or None,
    )))


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def fingerprint(item):
    # Category is editable metadata. Description distinguishes otherwise identical rows.
    return _digest([item[key] for key in FIELDS if key != "category"])


def _item(row):
    return dict(row) if isinstance(row, Mapping) else dict(zip(("id", "source", *FIELDS), row))


def _insert(conn, owner, source, item):
    return conn.execute(
        f"""INSERT INTO {_TABLE} (owner_id, source, {", ".join(FIELDS)}, dedup_fingerprint)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (owner_id, dedup_fingerprint) DO NOTHING RETURNING {_COLUMNS}""",
        (owner, source, *item.values(), fingerprint(item)),
    ).fetchone()


def create(conn, owner, data):
    row = _insert(conn, owner, "manual", transaction(data))
    if row is None:
        raise LedgerConflict()
    return _item(row)


def update(conn, owner, ident, data):
    item = transaction(data)
    assignments = ", ".join(f"{key} = %s" for key in FIELDS)
    try:
        # A concurrent edit can collide with the owner/fingerprint unique index.
        with conn.transaction():
            row = conn.execute(
                f"""UPDATE {_TABLE} SET {assignments}, dedup_fingerprint = %s
                    WHERE owner_id = %s AND id = %s RETURNING {_COLUMNS}""",
                (*item.values(), fingerprint(item), owner, str(UUID(ident))),
            ).fetchone()
    except UniqueViolation as exc:
        raise LedgerConflict() from exc
    if row is None:
        raise MissingTransaction()
    return _item(row)


def delete(conn, owner, ident):
    row = conn.execute(
        f"DELETE FROM {_TABLE} WHERE owner_id = %s AND id = %s RETURNING id",
        (owner, str(UUID(ident))),
    ).fetchone()
    if row is None:
        raise MissingTransaction()
    return {"deleted": True}


def list_items(conn, owner, filters):
    allowed = {"source", "direction", "category", "from", "to", "limit", "offset"}
    if set(filters) - allowed:
        raise ValueError("Invalid ledger filter")
    limit, offset = int(filters.get("limit", 100)), int(filters.get("offset", 0))
    if not 1 <= limit <= 250 or not 0 <= offset <= 2**31 - 1:
        raise ValueError("Invalid pagination")
    predicates, params = ["owner_id = %s"], [owner]
    for key in ("source", "direction", "category"):
        if key in filters:
            predicates.append(f"{key} = %s")
            params.append(_text(filters[key], 100))
    for key, operator in (("from", ">="), ("to", "<")):
        if key in filters:
            predicates.append(f"occurred_at {operator} %s")
            params.append(timestamp(filters[key]).isoformat())
    rows = conn.execute(
        f"""SELECT {_COLUMNS} FROM {_TABLE} WHERE {" AND ".join(predicates)}
            ORDER BY occurred_at DESC, id DESC LIMIT %s OFFSET %s""",
        (*params, limit, offset),
    ).fetchall()
    return {"items": [_item(row) for row in rows]}


def monthly(conn, owner, month):
    if not isinstance(month, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", month):
        raise ValueError("Expected Gregorian YYYY-MM")
    start = datetime.fromisoformat(month + "-01").replace(tzinfo=TEHRAN)
    end = start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1)
    totals = conn.execute(
        f"""SELECT coalesce(sum(amount_toman) FILTER (WHERE direction = 'income'), 0) AS income,
                   coalesce(sum(amount_toman) FILTER (WHERE direction = 'expense'), 0) AS expense, count(*) AS count
            FROM {_TABLE} WHERE owner_id = %s AND occurred_at >= %s AND occurred_at < %s""",
        (owner, start.isoformat(), end.isoformat()),
    ).fetchone()
    income, expense, count = (tuple(totals[key] for key in ("income", "expense", "count"))
                              if isinstance(totals, Mapping) else totals)
    return {"month": month, "income_toman": int(income), "expense_toman": int(expense),
            "net_toman": int(income) - int(expense), "count": count}


def preview_id(owner, source, rows):
    return _digest([owner, source, rows])


def preview(conn, owner, source, rows):
    hashes = [fingerprint(row["transaction"]) for row in rows if "transaction" in row]
    stored = set()
    if hashes:
        stored = {row["dedup_fingerprint"] if isinstance(row, Mapping) else row[0] for row in conn.execute(
            f"SELECT dedup_fingerprint FROM {_TABLE} WHERE owner_id = %s AND dedup_fingerprint = ANY(%s::text[])",
            (owner, hashes),
        ).fetchall()}
    seen = set()
    result = []
    for row in rows:
        item = row.get("transaction")
        if item is None:
            result.append(row)
            continue
        key = fingerprint(item)
        result.append({**row, "duplicate_in_ledger": key in stored, "duplicate_in_input": key in seen})
        seen.add(key)
    return {"preview_id": preview_id(owner, source, rows), "rows": result}


def confirm(conn, owner, source, rows, expected, selected):
    if expected != preview_id(owner, source, rows):
        raise LedgerConflict()
    if not isinstance(selected, list) or not selected or len(selected) > len(rows):
        raise ValueError("Select valid preview rows")
    by_id = {row["row"]: row.get("transaction") for row in rows}
    if any(type(number) is not int or by_id.get(number) is None for number in selected):
        raise ValueError("Select valid preview rows")
    if len(set(selected)) != len(selected):
        raise ValueError("Repeated row selection")
    inserted, duplicates = [], []
    with conn.transaction():
        # Consistent lock order limits deadlocks across concurrent overlapping imports.
        for number in sorted(selected, key=lambda n: (fingerprint(by_id[n]), n)):
            row = _insert(conn, owner, source, by_id[number])
            if row is None:
                duplicates.append(number)
            else:
                inserted.append({"row": number, "transaction": _item(row)})
    return {"inserted": sorted(inserted, key=lambda row: row["row"]), "duplicate_rows": sorted(duplicates)}
