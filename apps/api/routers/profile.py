"""Signed routes for owner-scoped financial profiles."""

import json

from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from src.phase4.calculators.health import monthly_surplus
from src.phase4.domain.ladder import LADDER, assess_ladder
from src.phase4.profile.service import latest_snapshot, save_snapshot


_PATH = b"/v1/profile"
_MAX_BODY_BYTES = 4096


def build_profile_router(signed_history, history_errors, history_error, *, include_learning=True):
    router = APIRouter()

    @router.api_route("/v1/profile", methods=["GET", "POST"])
    async def profile(request: Request):
        raw = bytearray()
        try:
            if request.scope.get("query_string"):
                raise ValueError()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > _MAX_BODY_BYTES:
                    raise ValueError()
                raw.extend(chunk)
            if request.method == "GET":
                if raw:
                    raise ValueError()

                def operation(ctx):
                    return latest_snapshot(ctx["conn"], ctx["owner"])
            else:
                def operation(ctx):
                    payload = json.loads(raw.decode("utf-8"))
                    return save_snapshot(ctx["conn"], ctx["owner"], payload)

            _, snapshot = await run_in_threadpool(
                signed_history, request, bytes(raw), _PATH, operation,
            )
        except (ValueError, RecursionError):
            return JSONResponse({"error": "INVALID_REQUEST"}, status_code=422,
                                headers={"Cache-Control": "no-store"})
        except history_errors as exc:
            return history_error(exc)
        if snapshot is None:
            return JSONResponse({"snapshot": None}, headers={"Cache-Control": "no-store"})
        amounts = {
            field: str(amount) for field, amount in snapshot.items() if field.endswith("_toman")
        }
        analytics = {
            "stages": [{"id": stage["id"], "title": stage["title"]} for stage in LADDER["stages"]],
            "current_stage": assess_ladder(snapshot).current_id,
            "monthly_surplus_toman": str(monthly_surplus(
                snapshot["monthly_income_toman"], snapshot["monthly_expenses_toman"],
                snapshot["monthly_installments_toman"])),
        }
        return JSONResponse({"snapshot": jsonable_encoder(snapshot), "analytics": analytics,
                             "amounts": amounts},
                            status_code=201 if request.method == "POST" else 200,
                            headers={"Cache-Control": "no-store"})

    from src.phase4.profile.memory import MemoryInput, MemoryProfile, delete_memory, get_memory, merge_memory

    async def memory_dispatch(request, field=None):
        raw = bytearray()
        path = b"/v1/profile/memory" + (b"/" + field.encode("utf-8") if field is not None else b"")
        try:
            if request.scope.get("query_string"):
                raise ValueError()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 16000:
                    raise ValueError()
                raw.extend(chunk)
            def operation(ctx):
                conn, owner = ctx["conn"], ctx["owner"]
                if ctx.get("session_transaction"):
                    conn.execute("SELECT set_config('app.owner_id', %s, true)", (owner,))
                if request.method == "PUT":
                    body = MemoryInput.model_validate_json(bytes(raw)).model_dump(exclude_unset=True)
                    return merge_memory(conn, owner, body)[0]
                if raw:
                    raise ValueError()
                return delete_memory(conn, owner, field) if field is not None else get_memory(conn, owner)
            _, result = await run_in_threadpool(signed_history, request, bytes(raw), path, operation)
        except LookupError:
            return JSONResponse({"error": "MEMORY_FIELD_NOT_FOUND"}, status_code=404, headers={"Cache-Control": "no-store"})
        except (ValueError, RecursionError):
            return JSONResponse({"error": "INVALID_REQUEST"}, status_code=422, headers={"Cache-Control": "no-store"})
        except history_errors as exc:
            return history_error(exc)
        return JSONResponse(jsonable_encoder(result), headers={"Cache-Control": "no-store"})

    @router.get("/v1/profile/memory", response_model=MemoryProfile)
    async def read_memory(request: Request):
        return await memory_dispatch(request)

    @router.put("/v1/profile/memory", response_model=MemoryProfile)
    async def update_memory(request: Request):
        return await memory_dispatch(request)

    @router.delete("/v1/profile/memory/{field}", response_model=MemoryProfile)
    async def remove_memory(request: Request, field: str):
        return await memory_dispatch(request, field)

    from apps.api.routers.cleo import build_cleo_router
    router.include_router(build_cleo_router(signed_history, history_errors, history_error))
    if include_learning:
        from apps.api.routers.learning import build_learning_router
        router.include_router(build_learning_router(signed_history, history_errors, history_error))
    return router
