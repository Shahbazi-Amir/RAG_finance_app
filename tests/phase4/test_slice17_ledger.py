"""Slice 17-A parser, signed route and local PostgreSQL acceptance tests."""

from io import BytesIO
import json
from zipfile import ZipFile

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import psycopg
import pytest

from apps.api.routers.documents import build_documents_router
from src.phase4.ingestion import ledger, ledger_import
from src.phase4.release.migrations import run_migrations
from test_slice8_release_pack import _BASELINE, postgres


CSV = (
    "date,direction,amount_rial,description,account\n"
    "2025-03-20 12:00,expense,120000,cafe,1234\n"
    "2025-03-20 12:00,expense,120000,cafe,1234\n"
    "2025-03-21 09:00,income,900000,pay,1234\n"
).encode()
SMS = """بانک ملی
برداشت: ۱۲۰٬۰۰۰ ریال
حساب: ۱۲۳۴
۱۴۰۳/۱۲/۳۰ ۱۲:۰۰
مانده: ۳۰۰٬۰۰۰
بانک ملت
واریز ۹۰٬۰۰۰ تومان
1404/01/01 09:00
بانک سامان
خرید: ۳۰۰٬۰۰۰ ریال
1404/01/02 12:30
بانک پاسارگاد
انتقال وجه به: ۵٬۰۰۰ تومان
1404/01/03 14:01"""


def _xlsx(data):
    rows = []
    for index, line in enumerate(data.decode().splitlines(), 1):
        cells = "".join(
            f'<c r="{chr(65 + column)}{index}" t="inlineStr"><is><t>{value}</t></is></c>'
            for column, value in enumerate(line.split(","))
        )
        rows.append(f'<row r="{index}">{cells}</row>')
    result = BytesIO()
    with ZipFile(result, "w") as archive:
        archive.writestr("[Content_Types].xml",
                         '<Types><Override ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>')
        archive.writestr("xl/workbook.xml",
                         '<workbook xmlns:r="urn:rels"><sheets><sheet name="Statement" r:id="r1"/></sheets></workbook>')
        archive.writestr("xl/_rels/workbook.xml.rels",
                         '<Relationships><Relationship Id="r1" Type="x/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        archive.writestr("xl/worksheets/sheet1.xml",
                         "<worksheet><sheetData>" + "".join(rows) + "</sheetData></worksheet>")
    return result.getvalue()


@pytest.mark.parametrize("filename,contents", [("statement.csv", CSV), ("statement.xlsx", _xlsx(CSV))])
def test_statement_rows_keep_duplicates_and_normalize_amounts(filename, contents):
    rows = ledger_import.tabular_rows(filename, contents)
    assert [row["row"] for row in rows] == [1, 2, 3]
    assert rows[0]["transaction"] == rows[1]["transaction"]
    assert rows[0]["transaction"]["amount_toman"] == 12000
    assert rows[2]["transaction"]["amount_toman"] == 90000
    assert rows[2]["transaction"]["direction"] == "income"


def test_multibank_sms_and_ambiguous_transfer():
    rows = ledger_import.sms_rows(SMS + "\nانتقال: ۱۰ ریال\n1404/01/04 10:00")
    assert [row["transaction"]["amount_toman"] for row in rows[:4]] == [12000, 90000, 30000, 5000]
    assert [row["transaction"]["direction"] for row in rows[:4]] == ["expense", "income", "expense", "expense"]
    assert rows[0]["transaction"]["occurred_at"] == "2025-03-20T08:30:00+00:00"
    assert rows[0]["transaction"]["account"] == "1234"
    assert rows[-1]["error"] == "INVALID_SMS_TRANSACTION"
    multiline = ledger_import.sms_rows("برداشت:\nمبلغ: ۱۲۰۰۰ ریال\nتاریخ: ۱۴۰۴/۰۱/۰۱\nساعت: ۹:۰۰")
    assert multiline[0]["transaction"]["occurred_at"] == "2025-03-21T05:30:00+00:00"


@pytest.fixture
def database(postgres):
    postgres.execute(_BASELINE)
    postgres.execute("INSERT INTO auth_l1.owners VALUES ('owner-two')")
    assert run_migrations(postgres).applied[-1] == "034_phase4_transaction_ledger.sql"
    return postgres


def _owner(conn, owner):
    conn.execute("SET LOCAL ROLE history_app")
    conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))


def test_rls_two_owners(database):
    conn = database
    payload = ledger_import.tabular_rows("s.csv", CSV)[0]["transaction"]
    with conn.transaction():
        _owner(conn, "owner-one")
        ledger.create(conn, "owner-one", payload)
    with conn.transaction():
        _owner(conn, "owner-two")
        assert conn.execute("SELECT id FROM coach_l1.transaction_ledger").fetchall() == []
        ledger.create(conn, "owner-two", payload)
        with pytest.raises((psycopg.errors.InsufficientPrivilege, RuntimeError), match="row-level security"):
            with conn.transaction():
                ledger.create(conn, "owner-one", {**payload, "amount_toman": 321})
    with conn.transaction():
        conn.execute("SET LOCAL ROLE history_app")
        assert conn.execute("SELECT id FROM coach_l1.transaction_ledger").fetchall() == []


@pytest.fixture
def client(database):
    def signed(request, raw, path, run):
        assert request.scope["raw_path"] == path
        owner = request.headers.get("x-test-signed-owner")
        if owner not in ("owner-one", "owner-two"):
            raise HTTPException(401)
        with database.transaction():
            _owner(database, owner)
            return None, run({"conn": database, "owner": owner})

    app = FastAPI()
    app.include_router(build_documents_router(signed, (), None))
    with TestClient(app, headers={"x-test-signed-owner": "owner-one"}) as test_client:
        yield test_client


@pytest.mark.parametrize("filename,contents", [("statement.csv", CSV), ("statement.xlsx", _xlsx(CSV))])
def test_confirm_selected_rows_and_recheck_duplicates(client, filename, contents):
    files = {"file": (filename, contents)}
    path = "/v1/ledger/tabular"
    preview = client.post(path + "/preview", files=files).json()
    assert preview["rows"][1]["duplicate_in_input"]
    assert not preview["rows"][0]["duplicate_in_ledger"]
    confirmation = {**files, "selection": (None, json.dumps({"preview_id": preview["preview_id"], "selected": [1, 2]}))}
    other = {"x-test-signed-owner": "owner-two"}
    assert client.post(path + "/confirm", files=confirmation, headers=other).status_code == 409
    invalid = {**files, "selection": (None, json.dumps({"preview_id": preview["preview_id"], "selected": [1, 999]}))}
    assert client.post(path + "/confirm", files=invalid).status_code == 422
    assert client.get("/v1/ledger").json()["items"] == []
    inserted = client.post(path + "/confirm", files=confirmation).json()
    assert [row["row"] for row in inserted["inserted"]] == [1]
    assert inserted["duplicate_rows"] == [2]
    assert client.post(path + "/confirm", files=confirmation).json()["duplicate_rows"] == [1, 2]
    assert client.post(path + "/preview", files=files).json()["rows"][0]["duplicate_in_ledger"]
    assert not client.post(path + "/preview", files=files, headers=other).json()["rows"][0]["duplicate_in_ledger"]
    assert len(client.get("/v1/ledger").json()["items"]) == 1


def test_manual_crud_sms_and_monthly_summary(client):
    base = "/v1/ledger"
    payload = {"direction": "expense", "amount_toman": "۲٬۵۰۰", "occurred_at": "2025-03-01T00:00",
               "category": "خرید"}
    created = client.post(base, json=payload)
    assert created.status_code == 201
    assert client.post(base, json=payload).status_code == 409
    path = base + "/" + created.json()["id"]
    other = {"x-test-signed-owner": "owner-two"}
    assert client.delete(path, headers=other).status_code == 404
    assert client.put(path, json={**payload, "amount_toman": 5000}, headers=other).status_code == 404
    assert client.put(path, json={**payload, "amount_toman": 5000}).json()["amount_toman"] == 5000
    assert len(client.get(base, params={"source": "manual", "category": "خرید"}).json()["items"]) == 1
    preview = client.post(base + "/sms/preview", json={"text": SMS}).json()
    confirmed = client.post(base + "/sms/confirm",
                            json={"text": SMS, "preview_id": preview["preview_id"], "selected": [2]})
    assert confirmed.status_code == 200 and len(confirmed.json()["inserted"]) == 1
    assert client.get(base + "/monthly", params={"month": "2025-03"}).json() == {
        "month": "2025-03", "income_toman": 90000, "expense_toman": 5000, "net_toman": 85000, "count": 2,
    }
    assert client.get(base + "/monthly", params={"month": "2025-03"}, headers=other).json()["count"] == 0
    assert client.delete(path).json() == {"deleted": True}
    assert client.delete(path).status_code == 404
