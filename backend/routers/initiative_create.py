"""Initiative 워크벤치 — TVPLAT Initiative 사전 검증 · 생성."""
from __future__ import annotations

import logging
from typing import Any, Literal

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from services.initiative_create_service import (
    InitiativeInputError,
    JiraCreateError,
    auth_capabilities,
    create_initiative,
    get_createmeta,
    preflight,
)

router = APIRouter(prefix="/api/initiative/create", tags=["initiative"])
log = logging.getLogger(__name__)


class PreflightBody(BaseModel):
    fields: dict[str, Any]


class CreateAuth(BaseModel):
    mode: Literal["ad", "token"] = "ad"
    jiraId: str = Field("", max_length=64)
    password: str = Field("", max_length=256, repr=False)


class CreateBody(BaseModel):
    fields: dict[str, Any]
    auth: CreateAuth
    dropInvalid: bool = True


@router.get("/meta")
async def create_meta(refresh: bool = False):
    caps = auth_capabilities()
    try:
        meta = await get_createmeta(force=refresh)
    except Exception as e:  # noqa: BLE001
        return {"auth": caps, "meta": {"available": False, "error": f"{type(e).__name__}"}, "fields": []}
    return {"auth": caps, "meta": {"available": True, "fieldCount": len(meta)}, "fields": list(meta.values())}


@router.post("/preflight")
async def create_preflight(body: PreflightBody):
    try:
        return await preflight(body.fields)
    except InitiativeInputError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("")
async def create(body: CreateBody):
    try:
        result = await create_initiative(
            body.fields,
            mode=body.auth.mode,
            jira_id=body.auth.jiraId.strip(),
            password=body.auth.password,
            drop_invalid=body.dropInvalid,
        )
    except InitiativeInputError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except JiraCreateError as e:
        status = e.status if e.status in (400, 401, 403, 404, 503) else 502
        raise HTTPException(
            status_code=status,
            detail={"message": str(e), "fieldErrors": e.field_errors},
        ) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Jira 연결 실패: {type(e).__name__}") from e
    log.info("initiative created key=%s via=%s by=%s", result["key"], result["via"], body.auth.jiraId or "token")
    return result
