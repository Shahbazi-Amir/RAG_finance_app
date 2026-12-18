"""Bounded OOXML and CSV extraction using explicit header and worksheet mappings."""

from datetime import date, timedelta
from io import BytesIO
import posixpath
import re
import unicodedata
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from src.phase4.calculators.currency import normalize_toman
from src.phase4.ingestion.storage import UploadError, csv_rows


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك", "01234567890123456789یک")
_XML_LIMIT = 12 * 1024 * 1024
_MAX_ROWS = 5000
_PREVIEW_ROWS = 250


def _key(value):
    normalized = unicodedata.normalize("NFKC", str(value)).translate(_DIGITS).casefold()
    return re.sub(r"[\W_]+", "", normalized)


def _xml(archive, name):
    info = archive.getinfo(name)
    if info.file_size > _XML_LIMIT:
        raise UploadError("حجم داخلی برگه بیش از حد مجاز است.")
    text = archive.read(info).decode("utf-8-sig")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise UploadError("ساختار XML اکسل مجاز نیست.")
    return ET.fromstring(text)


def _archive(data):
    archive = ZipFile(BytesIO(data))
    members = archive.infolist()
    if (len(members) > 250 or sum(member.file_size for member in members) > 42 * 1024 * 1024
            or len({member.filename for member in members}) != len(members)
            or any(member.flag_bits & 1 for member in members)):
        archive.close()
        raise UploadError("بستهٔ داخلی اکسل بیش از حد مجاز یا نامعتبر است.")
    return archive


def _column(ref):
    match = re.fullmatch(r"([A-Z]{1,3})[1-9][0-9]{0,6}", ref)
    if not match:
        raise UploadError("نشانی سلول اکسل معتبر نیست.")
    index = 0
    for letter in match[1]:
        index = 26 * index + ord(letter) - 64
    return index - 1


def xlsx_sheets(data):
    try:
        with _archive(data) as archive:
            types = _xml(archive, "[Content_Types].xml")
            if not any(item.get("ContentType") ==
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml" for item in types):
                raise UploadError("فایل، کارپوشهٔ xlsx معتبر نیست.")
            book = _xml(archive, "xl/workbook.xml")
            for name in archive.namelist():
                if not name.endswith(".rels"):
                    continue
                relationships = _xml(archive, name)
                for rel in relationships:
                    target = rel.get("Target", "")
                    if (rel.get("TargetMode", "").casefold() == "external"
                            or re.match(r"(?:[a-z][a-z0-9+.-]*:|//|\\)", target.strip(), re.I)):
                        raise UploadError("ارجاع بیرونی در فایل اکسل مجاز نیست.")
                if name == "xl/_rels/workbook.xml.rels":
                    relations = relationships
            if "xl/_rels/workbook.xml.rels" not in archive.namelist():
                raise UploadError("پیوند داخلیِ برگه‌های اکسل پیدا نشد.")
            targets = {
                rel.get("Id"): posixpath.normpath(
                    rel.get("Target", "").lstrip("/") if rel.get("Target", "").startswith("/")
                    else "xl/" + rel.get("Target", "")
                )
                for rel in relations if rel.get("Type", "").endswith("/worksheet")
                and rel.get("TargetMode") != "External"
            }
            shared = []
            if "xl/sharedStrings.xml" in archive.namelist():
                shared = ["".join(node.text or "" for node in item.iterfind(".//{*}t"))
                          for item in _xml(archive, "xl/sharedStrings.xml").iterfind("{*}si")]
            sheets, count = [], 0
            for sheet in book.iterfind("./{*}sheets/{*}sheet"):
                if len(sheets) >= 30:
                    raise UploadError("تعداد برگه‌های اکسل بیش از حد مجاز است.")
                ident = next((value for key, value in sheet.attrib.items() if key.endswith("}id")), None)
                target = targets.get(ident, "")
                if not target.startswith("xl/worksheets/") or not target.endswith(".xml"):
                    raise UploadError("مسیر برگهٔ اکسل معتبر نیست.")
                rows = []
                for item in _xml(archive, target).iterfind("./{*}sheetData/{*}row"):
                    row = []
                    for cell in item.iterfind("{*}c"):
                        value = cell.findtext("{*}v") or ""
                        kind = cell.get("t")
                        if kind == "s":
                            if not value.isascii() or not value.isdecimal() or len(value) > 8:
                                raise UploadError("رشتهٔ مشترک اکسل نامعتبر است.")
                            value = shared[int(value)]
                        elif kind == "inlineStr":
                            value = "".join(node.text or "" for node in cell.iterfind(".//{*}t"))
                        elif kind == "e":
                            value = ""
                        if not value:
                            continue
                        index = _column(cell.get("r", ""))
                        if index >= 80 or len(value) > 4000:
                            raise UploadError("تعداد ستون‌ها یا اندازهٔ سلول بیش از حد مجاز است.")
                        if len(row) <= index:
                            row.extend([""] * (index + 1 - len(row)))
                        row[index] = value
                    if row:
                        rows.append(row)
                        count += 1
                        if count > _MAX_ROWS:
                            raise UploadError("تعداد سطرهای اکسل بیش از حد مجاز است.")
                sheets.append((sheet.get("name", "")[:120], rows))
            if not sheets:
                raise UploadError("کارپوشهٔ اکسل هیچ برگهٔ قابل‌خواندن ندارد.")
            return sheets
    except (BadZipFile, KeyError, IndexError, UnicodeError, ET.ParseError, ValueError, NotImplementedError) as exc:
        if isinstance(exc, UploadError):
            raise
        raise UploadError("کارپوشهٔ اکسل معتبر نیست.") from exc


def _aliases(values):
    return {_key(alias): key for key, aliases in values.items() for alias in (key, *aliases)}


PROFILE = _aliases({
    "monthly_income": ("درآمد", "درآمد ماهانه", "جمع درآمد", "مجموع درآمد ماهانه", "income", "monthly income", "دریافتی ماهانه"),
    "monthly_expenses": ("هزینه", "هزینه ماهانه", "مخارج ماهانه", "جمع هزینه", "هزینهٔ ماهانه", "میانگین هزینه ماهانه"),
    "monthly_installments": ("مجموع اقساط", "جمع اقساط ماهانه", "اقساط ماهانه", "monthly installments"),
    "monthly_needs_amount": ("نیاز", "نیاز ماهانه", "مخارج ضروری", "هزینه نیازها", "هزینه های نیاز", "needs"),
    "monthly_wants_amount": ("خواسته", "خواسته ماهانه", "مخارج غیرضروری", "هزینه خواسته ها", "wants"),
    "monthly_housing_rent": ("اجاره", "اجاره مسکن", "اجاره ماهانه", "rent"),
    "emergency_fund_balance": ("صندوق اضطراری", "مانده صندوق اضطراری", "موجودی صندوق اضطراری", "emergency", "emergency fund"),
    "savings_fund_balance": ("صندوق پس انداز", "مانده صندوق پس انداز", "موجودی صندوق پس انداز", "savings", "savings fund"),
    "giving_fund_balance": ("صندوق یاری دیگران", "صندوق کمک به دیگران", "موجودی صندوق یاری", "مانده صندوق یاری دیگران", "giving fund"),
    "emergency_months_target": ("هدف صندوق اضطراری", "هدف اضطراری ماه", "تعداد ماه هدف", "ماه هدف", "ماههای هدف"),
})
TRANSACTION = _aliases({
    "date": ("تاریخ", "تاریخ تراکنش", "transaction date", "posting date"),
    "description": ("شرح", "شرح تراکنش", "توضیحات", "memo", "description", "جزئیات"),
    "amount": ("مبلغ", "مبلغ تومان", "مبلغ ریال", "مبلغ تراکنش", "amount", "value"),
    "type": ("نوع", "نوع تراکنش", "ماهیت", "direction", "transaction type"),
    "category": ("دسته", "دسته بندی", "گروه", "category"),
    "income": ("واریز", "بستانکار", "دریافت", "credit", "deposit"),
    "expense": ("برداشت", "بدهکار", "پرداخت", "debit", "withdrawal"),
})
ASSET = _aliases({
    "title": ("عنوان", "نام دارایی", "دارایی", "عنوان دارایی", "نام حساب", "شرح"),
    "amount": ("مبلغ", "ارزش", "ارزش فعلی", "ارزش دارایی", "ارزش روز", "مانده", "موجودی", "amount"),
    "asset_class": ("طبقه دارایی", "نوع دارایی", "گروه", "نوع", "category"),
    "is_income_generating": ("درآمدزا", "درآمد زا", "درآمدزا یا هزینه زا", "درآمدزا/هزینه زا", "درآمد زایی"),
    "is_insured": ("بیمه", "بیمه شده", "پوشش بیمه", "وضعیت بیمه"),
    "risk_insurance_plan": ("برنامه بیمه", "برنامه پوشش ریسک", "برنامه‌ریزی پوشش ریسک و بیمه", "پوشش ریسک"),
})
DEBT = _aliases({
    "title": ("عنوان", "عنوان بدهی", "نام بدهی", "شرح بدهی", "وام"),
    "lender": ("قرض‌دهنده", "وام دهنده", "بستانکار", "بانک"),
    "received_amount": ("مبلغ دریافتی", "اصل وام", "مبلغ وام"),
    "finance_cost": ("هزینه مالی", "هزینهٔ مالی", "سود وام"),
    "balance": ("مانده", "مانده بدهی", "مانده اصل بدهی", "باقیمانده بدهی"),
    "monthly_installment": ("قسط", "قسط ماهانه", "مبلغ قسط", "اقساط ماهانه"),
    "remaining_installments": ("اقساط باقی مانده", "تعداد اقساط باقی مانده", "اقساط باقیمانده"),
    "settlement_date": ("تاریخ تسویه", "سررسید نهایی", "تاریخ پایان"),
})
FUND = _aliases({
    "fund": ("صندوق", "نام صندوق", "نوع صندوق"),
    "balance": ("موجودی", "موجودی فعلی", "مانده", "مانده فعلی", "مبلغ", "موجودی صندوق", "مانده صندوق"),
    "bank": ("بانک", "نام بانک"),
    "account": ("حساب", "حساب بانکی", "نام حساب", "بانک یا حساب", "شماره حساب"),
    "goal": ("هدف", "هدف پس انداز"),
    "months": ("ماه", "تعداد ماه", "ماه هدف", "تعداد ماه هدف"),
})
_BUDGET = _aliases({"category": ("نوع", "ردیف", "عنوان", "گروه", "دسته", "دسته بندی"),
                    "amount": ("مبلغ", "مبلغ تومان", "مبلغ ریال", "مبلغ واقعی", "عملکرد", "مبلغ ماهانه", "جمع")})


def _money(value, unit="toman"):
    if not str(value).strip():
        return None
    raw = str(value).strip()
    if raw.startswith("(") and raw.endswith(")"):
        raw = "-" + raw[1:-1]
    if re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?[eE][+-]?[0-9]{1,2}", raw):
        from decimal import Decimal
        raw = format(Decimal(raw), "f")
    try:
        return normalize_toman(raw, unit)
    except ValueError:
        return None


def _header(row, names):
    return {mapped: index for index, cell in enumerate(row) if (mapped := names.get(_key(cell)))}


def _get(row, index, field):
    position = index.get(field, -1)
    return row[position].strip()[:1000] if 0 <= position < len(row) else ""


def _unit(row):
    return "rial" if any("ریال" in _key(cell) or _key(cell).endswith("rial") for cell in row) else "toman"


def _iso(value):
    text = value.translate(_DIGITS)[:40]
    if text.isdecimal() and len(text) <= 5 and 25000 <= int(text) <= 90000:
        return (date(1899, 12, 30) + timedelta(days=int(text))).isoformat()
    try:
        parsed = date.fromisoformat(text.replace("/", "-"))
        return parsed.isoformat() if parsed.year >= 1900 else None
    except ValueError:
        return None


def _flag(value):
    return _key(value) in {"true", "1", "yes", "y", "بله", "دارد", "درآمدزا", "بیمهشده", "فعال"}


def _periods(rows, warnings):
    months = {row["date"][:7] for row in rows if re.match(r"^\d{4}[-/]\d{2}", row["date"])}
    if len(months) > 1:
        warnings.append("تراکنش‌ها چند ماه را پوشش می‌دهند. ارقام تجمیعی‌اند؛ مقادیر ماهانه را پیش از تأیید بررسی کنید.")


def _transaction_rows(rows):
    for i, row in enumerate(rows[:25]):
        idx = _header(row, TRANSACTION)
        if (("amount" in idx or {"income", "expense"} & idx.keys())
                and ({"date", "description", "type", "category"} & idx.keys())):
            return [(line, idx, _unit(row)) for line in rows[i+1:]]
    return []


def _transactions(rows):
    result, totals, skipped = [], {}, 0
    for line, idx, unit in rows:
        direction = _key(_get(line, idx, "type"))
        category = _get(line, idx, "category")
        expense = _money(_get(line, idx, "expense"), unit)
        credit = _money(_get(line, idx, "income"), unit)
        value = _money(_get(line, idx, "amount"), unit)
        if value is None and (expense is not None or credit is not None):
            value = (credit or 0) - abs(expense or 0)
        if value is None:
            skipped += 1
            continue
        positive = direction in {"income", "deposit", "credit", "درآمد", "واریز", "دریافت", "بستانکار"}
        negative = direction in {"expense", "withdrawal", "debit", "هزینه", "خرج", "برداشت", "پرداخت", "بدهکار"}
        group = PROFILE.get(_key(category))
        income = positive or (not negative and group == "monthly_income") or (
            not negative and group not in {"monthly_needs_amount", "monthly_wants_amount", "monthly_housing_rent",
                                           "monthly_expenses", "monthly_installments"} and value > 0
        )
        kind = "income" if income else "expense"
        raw_date = _get(line, idx, "date").translate(_DIGITS)
        result.append({"date": _iso(raw_date) or raw_date[:40], "description": _get(line, idx, "description")[:250],
                       "amount": str(abs(value)), "type": kind, "category": category[:100]})
        primary = "monthly_income" if income else "monthly_expenses"
        totals[primary] = totals.get(primary, 0) + abs(value)
        if not income and group in ("monthly_housing_rent", "monthly_installments", "monthly_needs_amount", "monthly_wants_amount"):
            totals[group] = totals.get(group, 0) + abs(value)
    return result, totals, skipped


def _structured(rows, names, required):
    for i, row in enumerate(rows):
        idx = _header(row, names)
        if required <= idx.keys():
            sheet_unit = _unit(row)
            for line in rows[i+1:]:
                if not any(_get(line, idx, key) for key in required):
                    break
                yield line, idx, sheet_unit


def _book_sheet(name, rows, profile):
    sheet = _key(name)
    for row in rows:
        for i, cell in enumerate(row[:-1]):
            kind = PROFILE.get(_key(cell))
            if kind is not None and (amount := _money(row[i+1], _unit(row))) is not None and amount >= 0:
                profile[kind] = amount
    if "بودجه" in sheet or "budget" in sheet:
        for row, idx, unit in _structured(rows, _BUDGET, {"category", "amount"}):
            kind = PROFILE.get(_key(_get(row, idx, "category")))
            amount = _money(_get(row, idx, "amount"), unit)
            if kind and amount is not None and amount >= 0:
                profile[kind] = amount
    if "صندوق" in sheet or "fund" in sheet:
        fund_names = {"emergency_fund_balance": "emergency", "savings_fund_balance": "savings", "giving_fund_balance": "giving"}
        for row, idx, unit in _structured(rows, FUND, {"fund", "balance"}):
            key = PROFILE.get(_key(_get(row, idx, "fund")))
            value = _money(_get(row, idx, "balance"), unit)
            if key not in fund_names or value is None or value < 0:
                continue
            profile[key] = value
            bank, account, goal = (_get(row, idx, field) for field in ("bank", "account", "goal"))
            profile.setdefault("funds_meta_json", {})[fund_names[key]] = {
                "bank": bank[:160], "account": account[:160], "goals": [goal[:200]] if goal else [],
            }
            months = _money(_get(row, idx, "months"))
            if key == "emergency_fund_balance" and months is not None and 3 <= months <= 9:
                profile["emergency_months_target"] = months
    if any(label in sheet for label in ("دارایی", "ثروتخالص", "پوششریسک", "وجهنقد", "assets", "networth", "cash")):
        for row, idx, unit in _structured(rows, ASSET, {"title", "amount"}):
            title = _get(row, idx, "title")
            value = _money(_get(row, idx, "amount"), unit)
            if not title or value is None or value < 0:
                continue
            kind = _get(row, idx, "asset_class") or "سایر"
            if _key(kind) in {"وجهنقد", "نقد", "حساب", "حساببانکی", "cash"} or (
                ("وجهنقد" in sheet or sheet == "cash") and "دارایی" not in sheet
            ):
                profile.setdefault("cash_items_json", []).append({"title": title[:160], "amount": str(value)})
                continue
            profile.setdefault("assets_json", []).append({
                "title": title[:160], "amount": str(value), "asset_class": kind[:100],
                "is_income_generating": _flag(_get(row, idx, "is_income_generating")),
                "is_insured": _flag(_get(row, idx, "is_insured")),
                "risk_insurance_plan": _get(row, idx, "risk_insurance_plan")[:500],
            })
    if any(label in sheet for label in ("بدهی", "بازپرداخت", "debts", "repayment")):
        for row, idx, unit in _structured(rows, DEBT, {"title", "balance"}):
            title = _get(row, idx, "title")
            values = {key: _money(_get(row, idx, key), unit) or 0 for key in
                      ("received_amount", "finance_cost", "balance", "monthly_installment")}
            if not title or any(value < 0 for value in values.values()):
                continue
            profile.setdefault("debts_json", []).append({
                "title": title[:160], "lender": _get(row, idx, "lender")[:160],
                **{key: str(value) for key, value in values.items()},
                "remaining_installments": min(1200, max(0, _money(_get(row, idx, "remaining_installments")) or 0)),
                "settlement_date": _iso(_get(row, idx, "settlement_date")),
            })


def extract_sheets(sheets, *, use_book=True):
    manual, transactions, warnings, totals = {}, [], [], {}
    skipped = 0
    for name, sheet in sheets:
        if use_book:
            _book_sheet(name, sheet, manual)
        if not use_book or not name or "تراکنش" in _key(name) or "transaction" in _key(name):
            rows, summary, errors = _transactions(_transaction_rows(sheet))
            transactions.extend(rows)
            skipped += errors
            for key, value in summary.items():
                totals[key] = totals.get(key, 0) + value
    # General spreadsheets often use arbitrary sheet names.
    if use_book and not transactions and not manual:
        return extract_sheets(sheets, use_book=False)
    values = {**totals, **manual}
    if "monthly_expenses" not in values and {"monthly_needs_amount", "monthly_wants_amount"} & values.keys():
        values["monthly_expenses"] = values.get("monthly_needs_amount", 0) + values.get("monthly_wants_amount", 0)
    if "emergency_months_target" in values and not 3 <= values["emergency_months_target"] <= 9:
        values.pop("emergency_months_target")
        warnings.append("هدف ماه‌های صندوق اضطراری خارج از بازه است.")
    for key in ("cash_items_json", "assets_json", "debts_json"):
        if len(values.get(key, [])) > 50:
            values[key] = values[key][:50]
            warnings.append("بیش از ۵۰ مورد از یک گروه ترازنامه یافت شد. موارد باقی‌مانده را جداگانه بررسی کنید.")
    _periods(transactions, warnings)
    if skipped:
        warnings.append("برخی سطرهای دارای مبلغ نامعتبر وارد محاسبه نشدند.")
    if len(transactions) > _PREVIEW_ROWS:
        warnings.append("پیش‌نمایش، ۲۵۰ تراکنش نخست را نشان می‌دهد. جمع‌ها بر اساس همهٔ سطرهای خوانده‌شده‌اند.")
    if not values:
        warnings.append("ستون یا مقدار مالی قابل تشخیص نبود. می‌توانید داده را دستی وارد کنید.")
    result = {key: str(value) if type(value) is int and key != "emergency_months_target" else value
              for key, value in values.items()}
    return {"profile": result, "transactions": transactions[:_PREVIEW_ROWS]}, warnings


def extract_tabular(data, kind):
    sheets = xlsx_sheets(data) if kind == "excel" else [("", csv_rows(data))]
    return extract_sheets(sheets, use_book=kind == "excel")
