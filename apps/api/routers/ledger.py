"""Signed owner routes for the private transaction ledger.

Tabular preview accepts multipart with a file part. Confirmation resends the file
with a multipart selection part containing JSON with preview_id and selected
(an array of row IDs).
SMS preview accepts {"text": "..."}. Confirmation adds preview_id and selected
(an array of row IDs) to that JSON body.
"""

import json

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from apps.api.routers.documents import multipart, signed_payload
from src.phase4.ingestion import ledger, ledger_import
from src.phase4.ingestion.storage import MAX_MULTIPART, UploadError


def build_ledger_router(signed, history_errors, history_error):
    router = APIRouter(prefix="/v1/ledger")

    def response(data, status=200):
        return JSONResponse(jsonable_encoder(data), status_code=status, headers={"Cache-Control": "no-store"})

    def add(method, suffix, operation):
        is_file = operation.startswith("tabular_")
        is_import = is_file or operation.startswith("sms_")

        async def handler(request: Request, ident: str | None = None):
            raw = bytearray()
            limit = MAX_MULTIPART + 32_000 if is_file else 450_000 if is_import else 4096
            try:
                async for chunk in request.stream():
                    if len(chunk) + len(raw) > limit:
                        return response({"error": "LEDGER_BODY_TOO_LARGE"}, 413)
                    raw.extend(chunk)
                body = bytes(raw)
                proof_body = signed_payload(request, body, "upload") if is_file else body

                def run(ctx):
                    conn, owner = ctx["conn"], ctx["owner"]
                    query = dict(request.query_params)
                    if len(query) != len(request.query_params.multi_items()):
                        raise ValueError("Repeated filter")
                    if method in ("GET", "DELETE") and body:
                        raise ValueError("Unexpected body")
                    if operation == "list":
                        return ledger.list_items(conn, owner, query)
                    if operation == "monthly" and query.keys() == {"month"}:
                        return ledger.monthly(conn, owner, query["month"])
                    if operation == "monthly" or query:
                        raise ValueError("Unexpected query parameters")
                    if operation == "delete":
                        return ledger.delete(conn, owner, ident)
                    if is_file:
                        confirm = operation == "tabular_confirm"
                        filename, file_data, selection = multipart(
                            request.headers.get("content-type", ""), body, ledger_confirmation=confirm,
                        )
                        rows = ledger_import.tabular_rows(filename, file_data)
                        source = "tabular_import"
                        if confirm:
                            if not isinstance(selection, dict) or selection.keys() != {"preview_id", "selected"}:
                                raise ValueError("Invalid confirmation fields")
                            return ledger.confirm(conn, owner, source, rows, selection["preview_id"], selection["selected"])
                        return ledger.preview(conn, owner, source, rows)
                    data = json.loads(body)
                    if operation == "create":
                        return ledger.create(conn, owner, data)
                    if operation == "update":
                        return ledger.update(conn, owner, ident, data)
                    fields = {"text", "preview_id", "selected"} if operation == "sms_confirm" else {"text"}
                    if not isinstance(data, dict) or data.keys() != fields:
                        raise ValueError("Invalid SMS fields")
                    rows = ledger_import.sms_rows(data["text"])
                    if operation == "sms_confirm":
                        return ledger.confirm(conn, owner, "sms_paste", rows, data["preview_id"], data["selected"])
                    return ledger.preview(conn, owner, "sms_paste", rows)

                path = ("/v1/ledger" + suffix).format(ident=ident).encode("utf-8")
                _, result = await run_in_threadpool(signed, request, proof_body, path, run)
                return response(result, 201 if operation == "create" else 200)
            except ledger.MissingTransaction:
                return response({"error": "TRANSACTION_NOT_FOUND"}, 404)
            except ledger.LedgerConflict:
                return response({"error": "LEDGER_CONFLICT"}, 409)
            except UploadError as exc:
                return response({"error": "INVALID_LEDGER_UPLOAD"}, exc.status)
            except (ValueError, OverflowError, RecursionError):
                return response({"error": "INVALID_LEDGER_INPUT"}, 422)
            except history_errors as exc:
                return history_error(exc)

        # Keep the optional item ID out of the collection route's query schema.
        async def collection(request: Request):
            return await handler(request)

        endpoint = handler if "{ident}" in suffix else collection
        router.add_api_route(suffix, endpoint, methods=[method], name="ledger_" + operation)

    for method, suffix, operation in (
        ("GET", "", "list"), ("POST", "", "create"), ("GET", "/monthly", "monthly"),
        ("POST", "/tabular/preview", "tabular_preview"), ("POST", "/tabular/confirm", "tabular_confirm"),
        ("POST", "/sms/preview", "sms_preview"), ("POST", "/sms/confirm", "sms_confirm"),
        ("PUT", "/{ident}", "update"), ("DELETE", "/{ident}", "delete"),
    ):
        add(method, suffix, operation)
    return router
