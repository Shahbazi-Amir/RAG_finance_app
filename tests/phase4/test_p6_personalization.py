"""Regression coverage for owner consent, the learning path and document links."""

from contextlib import contextmanager
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

from src.phase3.rag_runtime.arvan_live_dispatch import ArvanLiveDispatch
from src.phase4.assessments.context import load_chat_presentation
from src.phase4.ingestion.service import normalize_payload
from src.phase4.ingestion.storage import UploadError
from src.phase4.ingestion.tabular_parser import extract_tabular
from src.phase4.ingestion.vision_adapter import extract_media
from src.phase4.orchestrator.cards import ChatPresentation
from src.phase4.orchestrator.schemas import OrchestratorDecision
from src.phase4.release.migrations import run_migrations
from test_slice10_assessment_packs import database  # noqa: F401
from test_slice13_document_ingestion import CSV, workbook


def test_ingestion_keeps_financial_values_and_removes_untrusted_destinations():
    original = "خرید,https://private.example/path"
    payload, _ = extract_tabular(CSV.replace("خوراک".encode(), b'"' + original.encode() + b'"'), "csv")
    assert payload["profile"]["monthly_expenses"] == "4000000"
    payload["transactions"][0]["description"] = "[حقوق](javascript:alert(1))"
    payload["transactions"][0]["category"] = "file:///private/password"
    checked = normalize_payload(payload)
    assert checked["transactions"][0]["description"] == "حقوق"
    assert checked["transactions"][0]["category"] == ""
    assert "private.example" not in repr(checked)
    assert checked["profile"] == payload["profile"]


@pytest.mark.parametrize(("target", "mode"), [
    ("https://example.test/worksheet", "External"),
    ("file:///private/worksheet", "External"),
    ("//127.0.0.1/worksheet", "Internal"),
])
def test_excel_rejects_external_relationships_even_outside_workbook_part(target, mode):
    source = BytesIO(workbook())
    output = BytesIO()
    with ZipFile(source) as incoming, ZipFile(output, "w") as archive:
        for name in incoming.namelist():
            archive.writestr(name, incoming.read(name))
        archive.writestr("xl/worksheets/_rels/sheet1.xml.rels",
                         f'<Relationships><Relationship Target="{target}" TargetMode="{mode}"/></Relationships>')
    with pytest.raises(UploadError, match="ارجاع بیرونی"):
        extract_tabular(output.getvalue(), "excel")


def test_local_pdf_reads_values_without_following_link_annotation():
    pypdf = pytest.importorskip("pypdf")
    from pypdf.annotations import Link
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(612, 792)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }),
        }),
    })
    contents = DecodedStreamObject()
    contents.set_data(b"BT /F1 14 Tf 40 720 Td (monthly income: 4000) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(contents)
    writer.add_annotation(0, Link(rect=(40, 710, 240, 740), url="https://untrusted.invalid/link"))
    stream = BytesIO()
    writer.write(stream)
    data = stream.getvalue()
    vision = Mock(side_effect=AssertionError("local extraction must not call Vision"))
    method, payload, _, _ = extract_media(data, "application/pdf", allowed=False,
                                          normalize=normalize_payload, transport=vision)
    assert method == "pdf_text"
    assert payload["profile"]["monthly_income"] == "4000"
    assert "untrusted.invalid" not in repr(payload)
    vision.assert_not_called()


def test_no_profile_or_document_queries_without_consent():
    conn = Mock()
    conn.execute.return_value.fetchone.return_value = {"answer_style": "standard", "profile_enabled": False, "documents_enabled": False}
    with patch("src.phase4.assessments.context.latest_snapshot") as profile, \
            patch("src.phase4.assessments.context.confirmed_chat_summary") as documents:
        result = load_chat_presentation(conn, "reader", None)
    profile.assert_not_called()
    documents.assert_not_called()
    assert result.summary == "" and not result.profile_enabled


@pytest.mark.parametrize("hypothetical", [False, True])
def test_dispatch_scopes_personal_context_and_bypasses_shared_cache(hypothetical):
    question = ("اگر کسی بخواهد بودجه‌بندی کند، از کجا شروع کند؟" if hypothetical
                else "برای بودجه‌بندی از کجا شروع کنم؟")
    convo = Mock()
    convo.route.return_value = OrchestratorDecision("CALL_RAG", "FINANCIAL_KB", standalone_query=question)
    service = ArvanLiveDispatch(None, Mock(), orchestrator=convo)
    binding = SimpleNamespace(owner_user_id="reader", attempt_trace_id="trace")
    service.attempt_ids["key"] = "attempt"
    service._schedule_retrieval = Mock()
    card = {"kind": "financial_health", "origin": "profile"}
    loader = Mock(return_value=ChatPresentation("سند تأییدشدهٔ خصوصی", [card], answer_style="concise"))
    try:
        service._orchestrate("key", binding, "message", question, (), presentation_loader=loader)
        scheduled = service._schedule_retrieval.call_args
        assert scheduled.args[3] == question
        assert scheduled.kwargs["cache_checked"]
        turns = scheduled.args[4]
        assert "پاسخ را کوتاه بنویس" in turns[-1]["answer"]
        assert ("سند تأییدشدهٔ خصوصی" in repr(turns)) == (not hypothetical)
        assert ("key" in service.attempt_cards) == (not hypothetical)
    finally:
        service.close()


def test_signed_preferences_and_document_lifecycle_are_owner_scoped(database, tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg.rows import dict_row

    from apps.api.routers.documents import build_documents_router
    from apps.api.routers.learning import build_learning_router
    from src.phase4.profile.service import save_snapshot

    run_migrations(database)
    monkeypatch.setenv("PHASE4_UPLOADS_DIR", str(tmp_path))

    @contextmanager
    def owner_transaction(owner):
        with database.transaction():
            database.execute("SET LOCAL ROLE history_app")
            database.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
            with database.cursor(row_factory=dict_row) as cursor:
                yield cursor

    def signed(request, raw, path, operation):
        assert request.scope["raw_path"] == path
        with owner_transaction(request.headers.get("x-test-owner", "reader")) as conn:
            return None, operation({"conn": conn, "owner": request.headers.get("x-test-owner", "reader")})

    with owner_transaction("reader") as conn:
        save_snapshot(conn, "reader", {"monthly_income": "1000", "monthly_expenses": "2000",
                                      "monthly_installments": "500", "emergency_fund": "0",
                                      "currency_input_unit": "toman"})
    app = FastAPI()
    app.include_router(build_learning_router(signed, (), None))
    app.include_router(build_documents_router(signed, (), None))
    prefs = "/v1/learning/preferences"
    choice = {"answer_style": "step_by_step", "profile_enabled": True, "documents_enabled": True}
    off = {"answer_style": "standard", "profile_enabled": False, "documents_enabled": False}
    default = {**off, "profile_enabled": True}
    with TestClient(app) as client:
        assert client.get(prefs).json()["preferences"] == default
        assert client.post(prefs, json={**choice, "profile_enabled": "true"}).status_code == 422
        saved = client.post(prefs, json=choice)
        assert saved.status_code == 200 and saved.json()["preferences"] == choice
        assert "کسری" in saved.json()["path"]["reason"]
        assert saved.headers["Cache-Control"] == "no-store"
        assert client.get(prefs, headers={"x-test-owner": "other"}).json()["preferences"] == default
        with owner_transaction("other") as conn:
            assert conn.execute("SELECT * FROM coach_l1.chat_preferences WHERE owner_id='reader'").fetchone() is None

        uploaded = client.post("/v1/documents/upload", files={"file": ("profile.csv", CSV)},
                               data={"target_type": "chat_context"})
        assert uploaded.status_code == 201
        draft = uploaded.json()["draft"]["id"]
        with owner_transaction("reader") as conn:
            assert "سند تأییدشدهٔ کاربر" not in load_chat_presentation(conn, "reader", None).summary
        response = client.post(f"/v1/documents/drafts/{draft}/confirm", json={"revision": 1})
        assert response.status_code == 200
        with owner_transaction("reader") as conn:
            presentation = load_chat_presentation(conn, "reader", None)
            assert "۱۲۰۰۰۰۰۰" not in presentation.summary
            assert "سند تأییدشدهٔ کاربر: درآمد ماهانه 12000000 تومان" in presentation.summary
            assert "پیشنهاد آموزشی" in presentation.summary
            assert presentation.answer_style == "step_by_step"
        assert client.post(prefs, json=off).status_code == 200
        with owner_transaction("reader") as conn:
            assert load_chat_presentation(conn, "reader", None).summary == ""
        assert client.post(prefs, json={**off, "documents_enabled": True}).status_code == 200
        with owner_transaction("reader") as conn:
            summary = load_chat_presentation(conn, "reader", None).summary
            assert summary.startswith("سند تأییدشدهٔ کاربر:")
            assert "پلهٔ فعلی" not in summary
        with owner_transaction("other") as conn:
            assert load_chat_presentation(conn, "other", None).summary == ""
