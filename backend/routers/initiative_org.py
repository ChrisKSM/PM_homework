"""Initiative 워크벤치 — davis-db-api 조직 프록시 (X-API-Key 는 BE 설정에서만)."""
from __future__ import annotations

import httpx
from fastapi import APIRouter, HTTPException, Query

from services.initiative_org_service import (
    DavisNotConfigured,
    davis_base_url,
    davis_configured,
    fetch_organization,
    fetch_team_organization,
)

router = APIRouter(prefix="/api/initiative/org", tags=["initiative"])


def _upstream_error(e: Exception) -> HTTPException:
    if isinstance(e, DavisNotConfigured):
        return HTTPException(status_code=503, detail=str(e))
    if isinstance(e, httpx.HTTPStatusError):
        return HTTPException(status_code=502, detail=f"davis-db-api HTTP {e.response.status_code}")
    return HTTPException(status_code=502, detail=f"davis-db-api 연결 실패: {type(e).__name__}")


@router.get("/ping")
async def org_ping():
    return {"configured": davis_configured(), "baseUrl": davis_base_url()}


@router.get("/teams")
async def org_teams(refresh: bool = Query(False)):
    try:
        org = await fetch_organization(force=refresh)
    except Exception as e:  # noqa: BLE001
        raise _upstream_error(e) from e
    return {"source": "davis-db-api", "organization": org}


@router.get("/teams/{team}/parts")
async def org_team_parts(team: str, refresh: bool = Query(False)):
    team = team.strip()
    if not team or len(team) > 100:
        raise HTTPException(status_code=400, detail="invalid team")
    try:
        org = await fetch_organization()
        if org and team not in org:
            raise HTTPException(status_code=404, detail="unknown team")
        data = await fetch_team_organization(team, force=refresh)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise _upstream_error(e) from e
    return {"source": "davis-db-api", "team": team, **data}
