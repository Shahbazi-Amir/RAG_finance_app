"""Authenticated multipart staging and separate finalization routes."""

from email import policy
from email.parser import BytesParser
from hashlib import sha256
import json
from uuid import uuid4
import logging
import re

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.ingestion import service
from src.phase4.billing.meter import connection_meter, meter_context
from src.phase4.billing.service import PlanQuotaExceeded
from src.phase4.ingestion.storage import MAX_MULTIPART, UploadError


_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_CONTENT_TYPE = re.compile(r'multipart/form-data\s*;\s*boundary=(?:"[A-Za-z0-9._+-]{1,70}"|[A-Za-z0-9._+-]{1,70})', re.I)
logger = logging.getLogger(__name__)


def signed_payload(request, raw, operation):
    marker = request.headers.get("x-document-body")
    if marker is None:
        return raw
    if marker != "sha256-v1" or operation not in ("upload", "edit"):
        raise ValueError("امضای بدنهٔ سند معتبر نیست.")
    media = request.headers.get("content-type", "")
    if operation == "upload" and not _CONTENT_TYPE.fullmatch(media) or operation == "edit" and media != "application/json":
        raise UploadError("نوع محتوای سند معتبر نیست.", 415)
    return f"phase4-document-body-v1\n{len(raw)}\n{sha256(raw).hexdigest()}\n{media}".encode("ascii")


def multipart(content_type, raw, *, ledger_confirmation=False):
    if not _CONTENT_TYPE.fullmatch(content_type):
        raise UploadError("فرمت بارگذاری باید multipart/form-data باشد.", 415)
    msg = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + raw
    )
    if not msg.is_multipart() or msg.defects:
        raise ValueError("ساختار بارگذاری معتبر نیست.")
    data = {}
    allowed = ("file", "selection") if ledger_confirmation else ("file", "target_type")
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if (part.is_multipart() or part.defects or part.get_content_disposition() != "form-data"
                or part.get("Content-Transfer-Encoding") is not None
                or name not in allowed or name in data):
            raise ValueError("فیلدهای بارگذاری معتبر نیستند.")
        value = part.get_payload(decode=True)
        if name == "file":
            filename = part.get_filename()
            if not isinstance(filename, str):
                raise ValueError("نام فایل معتبر نیست.")
            data[name] = (filename, value)
        else:
            if len(value) > (32_000 if name == "selection" else 40) or part.get_filename() is not None:
                raise ValueError("هدف ثبت سند معتبر نیست.")
            data[name] = value.decode("ascii")
    if "file" not in data:
        raise ValueError("فایل را انتخاب کنید.")
    if ledger_confirmation:
        if "selection" not in data:
            raise ValueError("Missing import selection")
        return (*data["file"], json.loads(data["selection"]))
    return (*data["file"], data.get("target_type", "financial_snapshot"))


def build_documents_router(signed, history_errors, history_error):
    router = APIRouter()

    def register(method, path, operation):
        async def dispatch(request: Request, ident=None):
            def response(status, data):
                return JSONResponse(jsonable_encoder(data), status_code=status, headers={"Cache-Control": "no-store"})

            cleanup = []
            committed = False
            try:
                limit = MAX_MULTIPART if operation == "upload" else 350_000 if operation == "edit" else 4096
                raw = bytearray()
                async for chunk in request.stream():
                    if len(raw) + len(chunk) > limit:
                        return response(413, {"error": "DOCUMENT_BODY_TOO_LARGE", "detail": "حجم درخواست بیش از حد مجاز است."})
                    raw.extend(chunk)
                body_bytes = bytes(raw)

                def run(ctx):
                    conn, owner = ctx["conn"], ctx["owner"]
                    if request.query_params or method in ("GET", "DELETE") and body_bytes:
                        raise ValueError("ساختار درخواست معتبر نیست.")
                    if ident is not None and not _ID.fullmatch(ident):
                        raise service.MissingDocument()
                    if operation == "upload":
                        file = multipart(request.headers.get("content-type", ""), body_bytes)
                        with meter_context(connection_meter(conn, ctx.get("request_id") or str(uuid4()))):
                            return service.stage_upload(conn, owner, *file, cleanup)
                    if operation == "list":
                        return {"items": service.list_documents(conn, owner)}
                    if operation == "detail":
                        return service.document_detail(conn, owner, ident)
                    if operation == "delete":
                        service.delete_document(conn, owner, ident, cleanup)
                        return {"deleted": True}
                    data = json.loads(body_bytes) if body_bytes else {}
                    draft = (service.edit_draft(conn, owner, ident, data) if operation == "edit"
                             else service.finalize_draft(conn, owner, ident, data, confirm=operation == "confirm"))
                    return {"draft": draft}

                target = path.format(ident=ident)
                args = (request, signed_payload(request, body_bytes, operation), target.encode("utf-8"), run)
                _, result = await run_in_threadpool(signed, *args) if operation == "upload" else signed(*args)
                committed = True
                return response(201 if operation == "upload" else 200, result)
            except PlanQuotaExceeded as exc:
                return JSONResponse({"code": exc.code, "usage": exc.details}, 429,
                                    headers={"Cache-Control": "no-store", "X-Chat-Error-Code": "QUOTA_OR_SESSION_EXPIRED"})
            except service.MissingDocument:
                return response(404, {"error": "DOCUMENT_NOT_FOUND"})
            except service.DraftConflict:
                return response(409, {"error": "DOCUMENT_DRAFT_CONFLICT"})
            except UploadError as exc:
                return response(exc.status, {"error": "INVALID_UPLOAD", "detail": str(exc)})
            except (UnicodeError, RecursionError, json.JSONDecodeError):
                return response(422, {"error": "INVALID_DOCUMENT_INPUT"})
            except ValueError as exc:
                return response(422, {"error": "INVALID_DOCUMENT_INPUT", "detail": str(exc)})
            except history_errors as exc:
                return history_error(exc)
            finally:
                for callback in cleanup:
                    try:
                        callback(committed)
                    except OSError:
                        logger.error("PHASE4_UPLOAD_CLEANUP_FAILED")

        if "{ident}" in path:
            async def item(request: Request, ident: str):
                return await dispatch(request, ident)
            endpoint = item
        else:
            async def collection(request: Request):
                return await dispatch(request)
            endpoint = collection
        router.add_api_route(path, endpoint, methods=[method], name="documents_" + operation)

    base = "/v1/documents"
    for method, suffix, operation in (
        ("POST", "/upload", "upload"), ("GET", "", "list"), ("GET", "/{ident}", "detail"),
        ("DELETE", "/{ident}", "delete"), ("PUT", "/drafts/{ident}", "edit"),
        ("POST", "/drafts/{ident}/confirm", "confirm"), ("POST", "/drafts/{ident}/discard", "discard"),
    ):
        register(method, base + suffix, operation)
    from apps.api.routers.ledger import build_ledger_router

    router.include_router(build_ledger_router(signed, history_errors, history_error))
    return router
