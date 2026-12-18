"""Deterministic parsers for UTF-8 statements, XLSX and pasted bank alerts."""

from datetime import date, datetime, timedelta
from decimal import Decimal
import re

from src.phase4.ingestion import ledger
from src.phase4.ingestion.storage import MAX_FILE, UploadError, csv_rows, validate_file
from src.phase4.ingestion.tabular_parser import (
    TRANSACTION, _aliases, _get, _header, _key, _money, xlsx_sheets,
)


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك٬٫", "01234567890123456789یک,.")
_DATE_PATTERN = r"(?:[0-9]{4}|[0-9]{2})[-/][0-9]{1,2}[-/][0-9]{1,2}"
_CLOCK = r"[0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?"
_DATE_TIME = re.compile(rf"(?P<day>{_DATE_PATTERN})(?:[ T،,-]+(?P<clock>{_CLOCK}))?")
_NUMBER = r"[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?"
_EVENT = re.compile(
    rf"^\s*(?P<label>انتقال[ \t]+(?:وجه[ \t]+)?(?:ورودی|خروجی|از|به)|"
    rf"برداشت|واریز|خرید|دریافت|پرداخت|انتقال(?:[ \t]+وجه)?)?[ \t]*[:：]?[ \t]*(?:\n[ \t]*)?"
    rf"(?:مبلغ[ \t]*:?[ \t]*)?(?P<sign>[+-])?[ \t]*(?P<amount>{_NUMBER})"
    rf"(?P<suffix>[+-])?(?:[ \t]*(?P<unit>ریال|تومان))?(?=$|\s|[؛،])",
    re.MULTILINE,
)
_ACCOUNT = re.compile(r"(?:شماره[ \t]+)?(?:حساب|کارت|سپرده)[ \t]*[:：]?[ \t]*([*xX0-9-]{3,40})")
_INCOME = {"income", "credit", "deposit", "واریز", "دریافت", "بستانکار", "درآمد", "انتقالورودی", "انتقالوجهاز", "انتقالاز"}
_EXPENSE = {"expense", "debit", "withdrawal", "برداشت", "پرداخت", "خرید", "بدهکار", "هزینه", "انتقالخروجی", "انتقالوجهبه", "انتقالبه"}
_HEADERS = TRANSACTION | _aliases({
    "date": ("تاریخ و زمان", "datetime", "occurred_at"),
    "time": ("زمان", "ساعت"),
    "amount": ("amount_toman", "amount_rial", "مبلغ تراکنش ریال", "مبلغ تراکنش تومان"),
    "account": ("حساب", "کارت", "شماره حساب", "شماره کارت", "account number", "card"),
})


def _jalali_year_start(year):
    # Day offset from Gregorian 1600-01-01 on the modern Iranian calendar.
    offset = year - 979
    cycles, remainder = divmod(offset, 33)
    days = cycles * 12053 + remainder * 365 + (remainder + 3) // 4
    return date(1600, 1, 1) + timedelta(days=79 + days)


def _statement_time(value):
    value = value.strip().translate(_DIGITS)
    if re.fullmatch(r"[0-9]{5}(?:\.[0-9]+)?", value) and 25000 <= Decimal(value) <= 90000:
        seconds = round(Decimal(value) * 86400)
        return (datetime(1899, 12, 30) + timedelta(seconds=seconds)).isoformat()
    match = _DATE_TIME.fullmatch(value)
    if not match:
        # Accept ISO timestamps with explicit offsets for standard exports.
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T.+", value):
            return ledger.timestamp(value).isoformat()
        raise ValueError("Invalid statement date")
    year, month, day = map(int, re.split("[-/]", match["day"]))
    if match["day"][2] in "-/":
        year += 1400 if year < 70 else 1300
    if 1300 <= year <= 1499:
        start = _jalali_year_start(year)
        leap = (_jalali_year_start(year + 1) - start).days == 366
        if not 1 <= month <= 12 or not 1 <= day <= (31 if month <= 6 else 30 if month < 12 else 29 + leap):
            raise ValueError("Invalid Solar Hijri date")
        offset = (month - 1) * 31 - max(month - 7, 0) + day - 1
        day_value = start + timedelta(days=offset)
    else:
        day_value = date(year, month, day)
    return day_value.isoformat() + "T" + (match["clock"] or "00:00").zfill(
        5 if (match["clock"] or "").count(":") < 2 else 8
    )


def _sms_transaction(event, message):
    sign = event["sign"] or event["suffix"]
    label = _key(event["label"] or "")
    if label in _INCOME or sign == "+":
        direction = "income"
    elif label in _EXPENSE or sign == "-":
        direction = "expense"
    else:
        raise ValueError("Ambiguous bank transfer")
    if (event["sign"] and event["suffix"]) or (sign == "+" and label in _EXPENSE) or (sign == "-" and label in _INCOME):
        raise ValueError("Conflicting SMS direction")
    when = _DATE_TIME.search(message)
    if when is None:
        raise ValueError("Missing SMS date")
    account = _ACCOUNT.search(message)
    when_text = when[0]
    if when["clock"] is None:
        clock = re.match(rf"\s*ساعت[ \t]*[:：]?[ \t]*({_CLOCK})", message[when.end():])
        if clock:
            when_text += " " + clock[1]
    return ledger.transaction({
        "direction": direction,
        "amount_toman": _money(event["amount"], event["unit"] or "rial"),
        "occurred_at": _statement_time(when_text),
        "description": event["label"] or ("واریز" if direction == "income" else "برداشت"),
        "account": account[1] if account else None,
    })


def sms_rows(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 65536:
        raise ValueError("Invalid SMS input")
    text = text.translate(_DIGITS).replace("\u200c", " ").replace("\r\n", "\n")
    # Known transaction headers start messages. Balance lines and bank names
    # cannot start a transaction, and no raw SMS is returned or stored.
    events = [event for event in _EVENT.finditer(text)
              if event["label"] or event["sign"] or event["suffix"]]
    if not events or len(events) > 500:
        raise ValueError("No supported SMS transactions or too many messages")
    rows = []
    for index, event in enumerate(events):
        end = events[index + 1].start() if index + 1 < len(events) else len(text)
        row = {"row": index + 1}
        try:
            row["transaction"] = _sms_transaction(event, text[event.end():end])
        except (ValueError, OverflowError):
            row["error"] = "INVALID_SMS_TRANSACTION"
        rows.append(row)
    return rows


def _tabular_transaction(line, columns, header):
    def get(field):
        return _get(line, columns, field)

    kind = _key(get("type"))
    if kind and kind not in _INCOME | _EXPENSE:
        raise ValueError("Unknown statement direction")
    supplied = {}
    for field in ("amount", "income", "expense"):
        value = get(field)
        if value:
            unit = "rial" if "ریال" in _key(header[columns[field]]) or _key(header[columns[field]]).endswith("rial") else "toman"
            supplied[field] = _money(value, unit)
            if supplied[field] is None:
                raise ValueError("Invalid statement amount")
    income, expense = supplied.get("income", 0), supplied.get("expense", 0)
    if income and expense:
        raise ValueError("Both debit and credit supplied")
    if income or expense:
        direction, amount = ("income", income) if income else ("expense", expense)
        if supplied.get("amount") not in (None, 0, amount, -amount):
            raise ValueError("Conflicting statement amounts")
        if kind and (kind in _INCOME) != (direction == "income"):
            raise ValueError("Conflicting statement direction")
    else:
        amount = supplied.get("amount", 0)
        direction = "income" if kind in _INCOME or (not kind and amount > 0) else "expense"
    when = get("date")
    if get("time"):
        when += " " + get("time")
    return ledger.transaction({
        "direction": direction, "amount_toman": abs(amount), "occurred_at": _statement_time(when),
        "category": get("category"), "description": get("description"), "account": get("account"),
    })


def tabular_rows(filename, data):
    _, kind, _, data = validate_file(filename, data, MAX_FILE)
    if kind not in ("excel", "csv"):
        raise UploadError("فقط فایل CSV یا XLSX پذیرفته می‌شود.", 415)
    sheets = xlsx_sheets(data) if kind == "excel" else [("", csv_rows(data))]
    result = []
    for sheet, lines in sheets:
        for index, header in enumerate(lines[:25]):
            columns = _header(header, _HEADERS)
            if "date" in columns and {"amount", "income", "expense"} & columns.keys():
                break
        else:
            continue
        # Positions refer to nonblank records in the shared reader's sheet.
        for position, line in enumerate(lines[index + 1:], index + 2):
            row = {"row": len(result) + 1, "sheet": sheet, "record": position}
            try:
                row["transaction"] = _tabular_transaction(line, columns, header)
            except (ValueError, OverflowError):
                row["error"] = "INVALID_STATEMENT_ROW"
            result.append(row)
    if not result:
        raise UploadError("ردیف تراکنش در فایل پیدا نشد.")
    return result
