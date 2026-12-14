"""Private document ingestion through the signed route contract and real PostgreSQL."""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import struct
import subprocess
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from zlib import compress, crc32

import pytest

from src.phase4.ingestion import storage, vision_adapter
from src.phase4.ingestion.service import confirmed_chat_summary, normalize_payload
from src.phase4.ingestion.tabular_parser import extract_tabular
from src.phase4.release.migrations import MIGRATION_DIR, MIGRATIONS, run_migrations
from test_slice10_assessment_packs import database  # noqa: F401


CSV = "\ufeffتاریخ,شرح,مبلغ,نوع,دسته\n۱۴۰۵/۰۹/۰۱,حقوق,۱۲۰۰۰۰۰۰,درآمد,\n۱۴۰۵/۰۹/۰۲,خوراک,۳۰۵۰۰۰۰,هزینه,نیاز\n۱۴۰۵/۰۹/۰۳,تفریح,۹۵۰۰۰۰,هزینه,خواسته\n".encode()
ROOT = Path(__file__).resolve().parents[2]


def workbook():
    sheets = {
        "تراکنش‌ها": [["تاریخ", "شرح", "مبلغ", "نوع"], ["2026-12-01", "حقوق", "12000000", "درآمد"]],
        "بودجهٔ ماهانه": [["دسته", "مبلغ واقعی"], ["درآمد ماهانه", "۱۲٬۰۰۰٬۰۰۰"],
                         ["هزینهٔ ماهانه", "4e6"], ["نیاز", "3050000"], ["خواسته", "950000"]],
        "سه صندوق مالی": [["نام صندوق", "مانده", "نام بانک", "ماه هدف"],
                         ["صندوق اضطراری", "22000000", "بانک آزمایشی", "6"],
                         ["صندوق پس‌انداز", "500000", "", ""], ["صندوق یاری دیگران", "250000", "", ""]],
        "وضعیت بدهی‌ها و برنامه بازپرداخت": [["عنوان بدهی", "مانده بدهی", "مبلغ قسط"],
                                           ["قرض آزمایشی", "1000000", "200000"]],
        "ثروت خالص، دارایی‌ها و پوشش ریسک": [
            ["نام دارایی", "ارزش", "نوع دارایی", "درآمدزا", "بیمه‌شده"],
            ["وجه نقد آزمایشی", "100000", "وجه نقد", "", ""],
            ["دارایی آزمایشی", "2000000", "سرمایه", "بله", "بله"],
        ],
        "یادداشت‌ها": [], "کاربرگ‌ها": [], "اهداف": [], "تاریخچه": [], "راهنما": [],
    }
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    meta = "http://schemas.openxmlformats.org/package/2006/relationships"
    content = "http://schemas.openxmlformats.org/package/2006/content-types"
    book = ET.Element("workbook", xmlns=ns)
    names = ET.SubElement(book, "sheets")
    rels = ET.Element("Relationships", xmlns=meta)
    types = ET.Element("Types", xmlns=content)
    ET.SubElement(types, "Override", PartName="/xl/workbook.xml",
                  ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    shared = ET.Element("sst", xmlns=ns)
    sink = BytesIO()
    with ZipFile(sink, "w") as archive:
        for index, (name, rows) in enumerate(sheets.items(), 1):
            ident = f"rId{index}"
            ET.SubElement(names, "sheet", {"name": name, "sheetId": str(index), "{"+relns+"}id": ident})
            filename = f"worksheets/sheet{index}.xml"
            ET.SubElement(rels, "Relationship", Id=ident, Target=filename, Type=relns+"/worksheet")
            ET.SubElement(types, "Override", PartName="/xl/"+filename,
                          ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
            page = ET.Element("worksheet", xmlns=ns)
            data = ET.SubElement(page, "sheetData")
            for number, line in enumerate(rows, 1):
                row = ET.SubElement(data, "row", r=str(number))
                for col, value in enumerate(line):
                    if not value:
                        continue
                    cell = ET.SubElement(row, "c", r=f"{chr(65+col)}{number}")
                    if value.isascii() and (value.isdecimal() or value == "4e6"):
                        ET.SubElement(cell, "v").text = value
                    else:
                        cell.set("t", "s")
                        ET.SubElement(cell, "v").text = str(len(shared))
                        ET.SubElement(ET.SubElement(shared, "si"), "t").text = value
            archive.writestr("xl/"+filename, ET.tostring(page, encoding="utf-8"))
        archive.writestr("[Content_Types].xml", ET.tostring(types, encoding="utf-8"))
        archive.writestr("xl/workbook.xml", ET.tostring(book, encoding="utf-8"))
        archive.writestr("xl/_rels/workbook.xml.rels", ET.tostring(rels, encoding="utf-8"))
        archive.writestr("xl/sharedStrings.xml", ET.tostring(shared, encoding="utf-8"))
    return sink.getvalue()


def jpeg():
    def segment(tag, data):
        return bytes((255, tag)) + (len(data)+2).to_bytes(2, "big") + data

    codes = bytes((1,)) + bytes(15) + b"\x00"
    return (b"\xff\xd8" + segment(225, b"Exif\x00\x00GPS PRIVATE 123")
            + segment(219, b"\x00" + bytes((1,))*64)
            + segment(192, b"\x08\x00\x01\x00\x01\x01\x01\x11\x00")
            + segment(196, b"\x00"+codes+b"\x10"+codes)
            + segment(218, b"\x01\x01\x00\x00\x3f\x00") + b"\x3f\xff\xd9")


def test_persian_csv_and_ten_sheet_workbook():
    csv, _ = extract_tabular(CSV, "csv")
    assert csv["profile"] == {"monthly_income": "12000000", "monthly_expenses": "4000000",
                              "monthly_needs_amount": "3050000", "monthly_wants_amount": "950000"}
    assert csv["transactions"][0]["date"] == "1405/09/01"
    book, _ = extract_tabular(workbook(), "excel")
    profile = book["profile"]
    assert profile["monthly_expenses"] == "4000000"
    assert profile["emergency_fund_balance"] == "22000000"
    assert profile["savings_fund_balance"] == "500000"
    assert profile["giving_fund_balance"] == "250000"
    assert profile["emergency_months_target"] == 6
    assert profile["debts_json"][0]["monthly_installment"] == "200000"
    assert profile["assets_json"][0]["is_income_generating"] and profile["assets_json"][0]["is_insured"]
    assert profile["cash_items_json"][0]["amount"] == "100000"


def test_metadata_stripping_and_file_validation(tmp_path, monkeypatch):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc32(tag+data))

    png = (storage.PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
           + chunk(b"eXIf", b"private-gps") + chunk(b"tEXt", b"private-text")
           + chunk(b"IDAT", compress(bytes(4))) + chunk(b"IEND", b""))
    assert b"private" not in storage.validate_file("file.png", png, len(png))[3]
    assert b"Exif" not in storage.validate_file("file.jpg", jpeg(), len(jpeg()))[3]
    with pytest.raises(storage.UploadError):
        storage.validate_file("../private.jpg", jpeg(), len(jpeg()))
    monkeypatch.setenv("PHASE4_UPLOADS_DIR", str(tmp_path))
    (tmp_path/"reader").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(OSError):
        storage.store("reader", "123", "csv", CSV)
    with pytest.raises(storage.UploadError):
        storage.validate_file("fake.pdf", b"plain data", 100)


def test_vision_enabled_and_pdf_text(monkeypatch):
    monkeypatch.setenv("PHASE4_VISION_ENABLED", "true")
    monkeypatch.setenv("PHASE4_VISION_API_URL", "https://vision.example.test/v1/chat/completions")
    monkeypatch.setenv("PHASE4_VISION_API_KEY", "synthetic-only")
    monkeypatch.setenv("PHASE4_VISION_MODEL", "test-model")
    sanitized = storage.validate_file("photo.jpg", jpeg(), 1000)[3]

    def mock(url, key, payload):
        assert url.startswith("https://vision.example.test")
        assert payload["model"] == "test-model"
        assert payload["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        return {"choices": [{"message": {"content": json.dumps({"profile": {"monthly_expenses": "۳۰۰۰"}})}}]}

    method, value, warnings, confidence = vision_adapter.extract_media(
        sanitized, "image/jpeg", allowed=True, normalize=normalize_payload, transport=mock,
    )
    assert method == "vision_llm" and value["profile"]["monthly_expenses"] == "3000"
    assert warnings and confidence["unverified"]
    monkeypatch.setenv("PHASE4_VISION_ENABLED", "false")
    method, value, warnings, _ = vision_adapter.extract_media(
        sanitized, "image/jpeg", allowed=True, normalize=normalize_payload, transport=mock,
    )
    assert method == "manual_fallback" and not value["profile"] and warnings
    monkeypatch.setattr(vision_adapter, "local_pdf_text", lambda _: "درآمد ماهانه: ۴۰۰۰\nهزینه ماهانه: ۳۰۰۰")
    method, value, _, _ = vision_adapter.extract_media(
        b"pdf fixture", "application/pdf", allowed=False, normalize=normalize_payload,
    )
    assert method == "pdf_text" and value["profile"]["monthly_income"] == "4000"


@pytest.mark.parametrize("mode", ["ip_test", "production"])
def test_compose_upload_volume_and_flags(mode, tmp_path):
    if not shutil.which("docker"):
        pytest.skip("Compose CLI is unavailable")
    from infra.phase4.deploy_config import config

    infra = ROOT / "infra/phase4"
    source = (infra / ".env.phase4.example").read_text()
    if mode == "production":
        source = source.replace("DEPLOY_MODE=ip_test", "DEPLOY_MODE=production").replace(
            "P4_DB_NAME=phase4_ephemeral", "P4_DB_NAME=ragfinance")
    sample = tmp_path / "input.env"
    sample.write_text(source)
    output = tmp_path / "compose.env"
    output.write_text("\n".join(f"{key}={value}" for key, value in config(sample).items()))
    result = subprocess.run(["docker", "compose", "--profile", mode, "--env-file", str(output), "-f",
                             str(infra / "docker-compose.phase4.yml"), "config", "--format", "json"],
                            check=True, capture_output=True, text=True)
    model = json.loads(result.stdout)
    assert model["services"]["api"]["environment"]["PHASE4_VISION_ENABLED"] == "false"
    assert any(vol.get("source") == "uploads" for vol in model["services"]["api"]["volumes"])


def test_http_stage_edit_confirm_delete_and_all_targets(database, tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row

    from apps.api.product_session_api import build_admin_router
    from apps.api.routers.documents import build_documents_router
    from apps.api.routers.memar import build_memar_router
    from apps.api.routers.reviews import build_reviews_router

    monkeypatch.setenv("PHASE4_UPLOADS_DIR", str(tmp_path))
    monkeypatch.setenv("PHASE4_VISION_ENABLED", "false")
    assert run_migrations(database).applied == MIGRATIONS
    assert run_migrations(database).already_applied == MIGRATIONS
    database.execute((MIGRATION_DIR / "026_phase4_document_ingestion.sql").read_text())
    database.execute("""
        INSERT INTO auth_l1.owners VALUES ('reviewer-doc');
        INSERT INTO coach_l1.organizations(name,slug) VALUES ('Test','documents-test');
        INSERT INTO coach_l1.organization_members(org_id,user_id,role)
        SELECT id,'administrator','admin' FROM coach_l1.organizations
        UNION ALL SELECT id,'reviewer-doc','specialist' FROM coach_l1.organizations;
    """)

    @contextmanager
    def as_owner(owner):
        with database.transaction():
            database.execute("SET LOCAL ROLE history_app")
            database.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
            with database.cursor(row_factory=dict_row) as cursor:
                class Connection:
                    def execute(self, query, params=()):
                        return cursor.execute(query, params)
                yield Connection()

    def signed(request, raw, path, action, **kwargs):
        assert request.scope["raw_path"] == path
        actor = request.headers.get("x-test-owner", "reader")
        with as_owner(actor) as conn:
            return None, action({"conn": conn, "owner": actor})

    app = FastAPI()
    for builder in (build_documents_router, build_memar_router, build_reviews_router, build_admin_router):
        app.include_router(builder(signed, (), None))
    docs = "/v1/documents"
    other = {"x-test-owner": "other"}

    def tally(table):
        return database.execute(f"SELECT count(*) FROM coach_l1.{table}").fetchone()[0]

    with TestClient(app) as client:
        def upload(filename, value, target="financial_snapshot"):
            result = client.post(docs + "/upload", files={"file": (filename, value)}, data={"target_type": target})
            assert result.status_code == 201, result.text
            return result.json()

        first = upload("عمارت.xlsx", workbook())
        assert first["document"]["original_filename"] == "عمارت.xlsx"
        assert first["document"]["extraction_method"] == "deterministic_excel"
        assert first["draft"]["status"] == "staged"
        assert tally("financial_snapshots") == tally("user_worksheets") == tally("specialist_review_requests") == 0
        doc = docs + "/" + first["document"]["id"]
        draft = docs + "/drafts/" + first["draft"]["id"]
        body = {"payload": first["draft"]["extracted_payload_json"], "revision": 1}
        body["payload"]["profile"]["emergency_fund_balance"] = "24000000"
        assert client.get(doc, headers=other).status_code == 404
        assert client.delete(doc, headers=other).status_code == 404
        assert client.put(draft, headers=other, json=body).status_code == 404
        assert client.post(draft + "/confirm", headers=other, json={}).status_code == 404
        assert client.get(docs, headers=other).json() == {"items": []}
        assert client.get(doc).status_code == 200
        edited = client.put(draft, json=body)
        assert edited.status_code == 200 and edited.json()["draft"]["revision"] == 2, edited.text
        assert tally("financial_snapshots") == 0
        assert client.post(draft + "/confirm", json={"revision": 1}).status_code == 409
        confirmed = client.post(draft + "/confirm", json={"revision": 2})
        assert confirmed.status_code == 200, confirmed.text
        assert client.post(draft + "/confirm", json={"revision": 2}).json() == confirmed.json()
        assert tally("financial_snapshots") == 1
        snapshot = client.get("/v1/profile/memar-summary").json()
        funds = snapshot["summary"]["three_funds"]
        assert funds["balances"]["emergency"] == "24000000"
        assert funds["monthly_rates_pct"]["savings"] == 15
        assert snapshot["summary"]["balance_sheet"]["net_worth"] == "25850000"

        photo = upload("image.jpeg", jpeg(), "specialist_review")
        stored = tmp_path/"reader"/(photo["document"]["id"]+".jpeg")
        assert photo["document"]["exif_stripped"] and photo["document"]["extraction_method"] == "manual_fallback"
        assert b"Exif" not in stored.read_bytes() and b"GPS PRIVATE" not in stored.read_bytes()
        assert sha256(stored.read_bytes()).hexdigest() == photo["document"]["sha256_hex"]
        review = docs + "/drafts/" + photo["draft"]["id"]
        assert tally("specialist_review_requests") == 0
        case = client.post(review + "/confirm", json={})
        assert case.status_code == 200, case.text
        code = case.json()["draft"]["committed_ref_json"]["case_code"]
        detail = client.get("/v1/specialist/reviews/" + code, headers={"x-test-owner": "reviewer-doc"})
        assert detail.json()["anonymized_payload_json"]["document_import"] is True
        assert "image.jpeg" not in detail.text and "GPS PRIVATE" not in detail.text
        assert client.delete(docs + "/" + photo["document"]["id"]).status_code == 200
        assert not stored.exists()
        assert client.get(docs + "/" + photo["document"]["id"]).status_code == 404

        csv = upload("rows.csv", CSV, "chat_context")
        path = docs + "/drafts/" + csv["draft"]["id"]
        assert csv["document"]["extraction_method"] == "deterministic_csv"
        with as_owner("reader") as conn:
            assert not confirmed_chat_summary(conn, "reader")
        assert client.post(path + "/confirm", json={}).status_code == 200
        with as_owner("reader") as conn:
            assert "12000000" in confirmed_chat_summary(conn, "reader")
        with as_owner("other") as conn:
            assert not confirmed_chat_summary(conn, "other")
        assert tally("financial_snapshots") == 1

        entry = upload("worksheet.csv", CSV, "worksheet")
        path = docs + "/drafts/" + entry["draft"]["id"]
        worksheet = {"worksheet_type": "purchase_filter", "title": "کاربرگ ثبت‌شده",
                     "payload_json": {"really_need": True, "need_now": False, "has_alternative": False, "amount": "500"}}
        assert client.put(path, json={"payload": {"worksheet": worksheet}}).status_code == 200
        assert tally("user_worksheets") == 0
        assert client.post(path + "/confirm", json={}).status_code == 200
        assert tally("user_worksheets") == 1

        discarded = upload("discard.csv", CSV)
        path = docs + "/drafts/" + discarded["draft"]["id"]
        assert client.post(path + "/discard", json={}).status_code == 200
        assert client.post(path + "/confirm", json={}).status_code == 409
        assert tally("financial_snapshots") == 1
        assert client.post(docs + "/upload", files={"file": ("fake.xlsx", CSV)}).status_code == 422
        assert client.put("/v1/admin/settings", headers={"x-test-owner": "administrator"},
                          json={"upload_max_size_mb": 1}).status_code == 200
        assert client.post(docs + "/upload", files={"file": ("large.csv", b"a"*(1024*1024+1))}).status_code == 413
        assert client.delete(doc).status_code == 200 and tally("financial_snapshots") == 1
    assert run_migrations(database).applied == ()


def test_large_multipart_digest_and_delete_use_existing_assertion_verifier():
    from time import time

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from jwt import encode
    from starlette.requests import Request

    from apps.api.product_session_api import BFFServiceVerifier, TrustRejected, wire_request
    from apps.api.routers.documents import signed_payload

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    verifier = BFFServiceVerifier(issuer="urn:test", audience="urn:product", public_keys={"test": pub})

    def token(method, path, body):
        now = int(time())
        return encode({"iss": "urn:test", "aud": "urn:product", "iat": now, "nbf": now, "exp": now+25,
                       "jti": "Z"*32, "method": method, "raw_path_sha256": sha256(path).hexdigest(),
                       "raw_query_sha256": sha256(b"").hexdigest(), "body_sha256": sha256(body).hexdigest(),
                       "body_len": len(body), "session_ref": "R"*48, "owner_id": "reader", "epoch": 0, "generation": 0},
                      key, algorithm="RS256", headers={"kid": "test", "typ": "JWT"})

    actual = b"a" * (10 * 1024 * 1024)
    content_type = b"multipart/form-data; boundary=unit-test"
    scope = {"type": "http", "method": "POST", "raw_path": b"/v1/documents/upload", "query_string": b"",
             "headers": [(b"content-type", content_type), (b"content-length", str(len(actual)).encode()),
                         (b"x-document-body", b"sha256-v1")]}
    req = Request(scope)
    digest = signed_payload(req, actual, "upload")
    method, path, query, body = wire_request(scope, digest)
    proof = token(method, path, body)
    verifier.verify(proof, method=method, raw_path=path, raw_query=query, raw_body=body)
    changed = signed_payload(req, actual[:-1] + b"b", "upload")
    with pytest.raises(TrustRejected):
        verifier.verify(proof, method=method, raw_path=path, raw_query=query, raw_body=changed)
    with pytest.raises(TrustRejected):
        changed_scope = {**scope, "headers": [(b"content-type", b"multipart/form-data; boundary=changed"),
                                              (b"x-document-body", b"sha256-v1")]}
        verifier.verify(proof, method=method, raw_path=path, raw_query=query,
                        raw_body=signed_payload(Request(changed_scope), actual, "upload"))

    path = b"/v1/documents/00000000-0000-0000-0000-000000000001"
    verifier.verify(token("DELETE", path, b""), method="DELETE", raw_path=path, raw_query=b"", raw_body=b"")
