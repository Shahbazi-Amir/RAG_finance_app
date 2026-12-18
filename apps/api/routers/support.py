"""Signed support ticket creation, owner reads and admin response routes."""

from fastapi import APIRouter, Request

from apps.api.routers.billing import signed_json
from src.phase4.support.service import tickets


def build_support_router(signed, history_errors, history_error):
    router = APIRouter()

    async def dispatch(request, path, operation, ticket_id=None):
        return await signed_json(
            request, path, signed, history_errors, history_error,
            lambda ctx, payload: tickets(ctx["conn"], operation, ticket_id, payload),
            status=201 if operation == "create" else 200, query=operation in ("list", "admin_list"),
        )

    @router.get("/v1/support/tickets")
    async def own_tickets(request: Request):
        return await dispatch(request, "/v1/support/tickets", "list")

    @router.post("/v1/support/tickets")
    async def create(request: Request):
        return await dispatch(request, "/v1/support/tickets", "create")

    @router.get("/v1/support/tickets/{ticket_id}")
    async def detail(request: Request, ticket_id: str):
        return await dispatch(request, f"/v1/support/tickets/{ticket_id}", "get", ticket_id)

    @router.patch("/v1/support/tickets/{ticket_id}")
    async def edit(request: Request, ticket_id: str):
        return await dispatch(request, f"/v1/support/tickets/{ticket_id}", "edit", ticket_id)

    @router.get("/v1/admin/support/tickets")
    async def admin_tickets(request: Request):
        return await dispatch(request, "/v1/admin/support/tickets", "admin_list")

    @router.post("/v1/admin/support/tickets/{ticket_id}/response")
    async def respond(request: Request, ticket_id: str):
        return await dispatch(request, f"/v1/admin/support/tickets/{ticket_id}/response", "respond", ticket_id)

    return router
