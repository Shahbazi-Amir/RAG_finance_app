"""Typed owner-scoped coaching REST operations for both authentication modes."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from src.phase4.coaching.checkin import get_checkin, record_checkin
from src.phase4.coaching.roadmap import RoadmapItemNotFound, promote_item_to_action, refresh_roadmap, set_item_status

Status = Literal["active", "completed", "dismissed"]
Bucket = Literal["emergency", "medium_term", "long_term", "learning"]
Signal = Literal["financial_snapshot", "debt_details", "qualitative_goal", "base_assessment"]


class ItemStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Status


class RoadmapItem(BaseModel):
    id: UUID
    item_key: str
    bucket: Bucket
    title: str
    rationale: str
    priority_rank: int
    status: Status
    horizon_label: str
    linked_action_id: str | None
    linked_course_code: str | None
    linked_lesson_code: str | None
    linked_worksheet_code: str | None
    source_goal_ref: str | None
    rule_version: str
    created_at: datetime
    updated_at: datetime


class CoachingRoadmap(BaseModel):
    emergency: list[RoadmapItem]
    medium_term: list[RoadmapItem]
    long_term: list[RoadmapItem]
    learning: list[RoadmapItem]


class ProgressDelta(BaseModel):
    score_delta: int | None
    emergency_months_delta: float | None
    debt_ratio_delta: float | None
    competency_step_delta: int | None
    previous_competency_step: str | None
    completed_actions_count_delta: int | None
    open_actions_count_delta: int | None


class NextBestAction(BaseModel):
    kind: Literal["roadmap", "action"]
    title: str
    roadmap_item_id: UUID | None
    action_id: str | None


class CoachingAction(BaseModel):
    id: str
    title: str
    category: Literal["budget", "debt", "savings", "emergency", "planning"]
    priority: Literal["high", "medium", "low"]
    source: Literal["manual", "chat", "profile", "assessment", "suggestion"]
    is_completed: bool
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class CoachingCheckin(BaseModel):
    id: UUID | None
    created_at: datetime | None
    health_score: int | None
    competency_step: str | None
    emergency_months: float | None
    debt_ratio: float | None
    completed_actions_count: int
    open_actions_count: int
    progress_delta: ProgressDelta
    stalled_actions: list[CoachingAction]
    next_best_action: NextBestAction | None
    missing_signals: list[Signal]
    next_positioning_question: str | None
    reassessment_due: bool
    summary_text: str


def build_coaching_router(signed_history, history_errors, history_error):
    router = APIRouter(prefix="/v1/coaching")

    async def execute(request, response, path, operation, *, payload=False):
        if request.scope.get("query_string"):
            raise HTTPException(422, "Query parameters are not supported")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > (4096 if payload else 0):
                raise HTTPException(422, "Invalid coaching request body")
            raw.extend(chunk)

        def run(ctx):
            # The direct Signed BFF app supplies the history transaction.
            ctx["conn"].execute("SELECT set_config('app.owner_id', %s, true)", (ctx["owner"],))
            return operation(ctx["conn"], ctx["owner"], bytes(raw))

        try:
            _, result = await run_in_threadpool(signed_history, request, bytes(raw), path.encode(), run)
        except RoadmapItemNotFound:
            raise HTTPException(404, "Coaching item not found") from None
        except ValueError:
            raise HTTPException(422, "Invalid coaching request") from None
        except history_errors as exc:
            return history_error(exc)
        response.headers["Cache-Control"] = "no-store"
        return result

    @router.get("/roadmap", response_model=CoachingRoadmap)
    @router.post("/roadmap/refresh", response_model=CoachingRoadmap)
    async def roadmap(request: Request, response: Response):
        path = "/roadmap" if request.method == "GET" else "/roadmap/refresh"
        return await execute(request, response, "/v1/coaching" + path,
                             lambda conn, owner, _: refresh_roadmap(conn, owner))

    @router.patch("/roadmap/items/{item_id}", response_model=RoadmapItem, openapi_extra={
        "requestBody": {"required": True, "content": {"application/json": {
            "schema": ItemStatus.model_json_schema(),
        }}},
    })
    async def patch_item(item_id: UUID, request: Request, response: Response):
        return await execute(request, response, f"/v1/coaching/roadmap/items/{item_id}",
                             lambda conn, owner, raw: set_item_status(
                                 conn, owner, item_id, ItemStatus.model_validate_json(raw).status),
                             payload=True)

    @router.post("/roadmap/items/{item_id}/to-action", response_model=CoachingAction)
    async def to_action(item_id: UUID, request: Request, response: Response):
        return await execute(request, response, f"/v1/coaching/roadmap/items/{item_id}/to-action",
                             lambda conn, owner, _: promote_item_to_action(conn, owner, item_id))

    @router.get("/checkin", response_model=CoachingCheckin)
    @router.post("/checkin", response_model=CoachingCheckin, status_code=201)
    async def checkin(request: Request, response: Response):
        operation = get_checkin if request.method == "GET" else record_checkin
        return await execute(request, response, "/v1/coaching/checkin",
                             lambda conn, owner, _: operation(conn, owner))

    return router
