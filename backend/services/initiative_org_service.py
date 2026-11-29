"""
Initiative 워크벤치 — 조직(팀 · 파트 · 멤버) 조회.

Davis InitiativePage 와 동일한 davis-db-api 엔드포인트를 BE 에서 프록시한다.
  GET {davis}/rps/organization                    → { 팀명: { ep-id: [이름, 직급, 팀명, 이메일, 사번] } }
  GET {davis}/mongodb/team_organizations/{팀명}   → { parts: { 파트: [{ep_id|email}] }, team_staff: [...] }
API key 는 FE 에 노출하지 않는다 (X-API-Key 는 BE settings 에서만).
"""
from __future__ import annotations

import os
import time
from typing import Any
from urllib.parse import quote

import httpx

from config import settings

DEFAULT_DAVIS_DB_API_BASE_URL = "https://davis-db-api.apps.axstudio.lge.com"
_TTL_SECONDS = 600

_cache: dict[str, tuple[float, Any]] = {}


class DavisNotConfigured(RuntimeError):
    pass


def _runtime_var(*keys: str) -> str:
    try:
        from dej_variables import runtime_get
    except ImportError:
        runtime_get = os.getenv
    for key in keys:
        val = (runtime_get(key) or "").strip()
        if val:
            return val
    return ""


def davis_api_key() -> str:
    # Davis InitiativePage FE 는 cfg['VALID_API_KEY'] 로 davis-db-api 호출
    return (settings.davis_db_api_key or "").strip() or _runtime_var(
        "DAVIS_DB_API_KEY", "VALID_API_KEY", "REACT_APP_VALID_API_KEY"
    )


def davis_base_url() -> str:
    base = (settings.davis_db_api_base_url or "").strip() or _runtime_var("DAVIS_DB_API_BASE_URL")
    return (base or DEFAULT_DAVIS_DB_API_BASE_URL).rstrip("/")


def davis_configured() -> bool:
    return bool(davis_api_key())


def _unwrap(payload: Any) -> Any:
    if isinstance(payload, dict) and "data" in payload and payload["data"] is not None:
        return payload["data"]
    return payload


async def _davis_get(path: str) -> Any:
    key = davis_api_key()
    if not key:
        raise DavisNotConfigured("DAVIS_DB_API_KEY (또는 VALID_API_KEY) 미설정")
    url = f"{davis_base_url()}{path}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(url, headers={"X-API-Key": key, "Accept": "application/json"})
        resp.raise_for_status()
        return _unwrap(resp.json())


async def _cached(cache_key: str, loader, force: bool) -> Any:
    now = time.monotonic()
    hit = _cache.get(cache_key)
    if hit and not force and hit[0] > now:
        return hit[1]
    value = await loader()
    _cache[cache_key] = (now + _TTL_SECONDS, value)
    return value


def normalize_organization(raw: Any) -> dict[str, dict[str, list[str]]]:
    """팀명 → {ep-id: info[]} 형태만 남긴다 (info 가 list 가 아니면 빈 list)."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, list[str]]] = {}
    for team, members in raw.items():
        if not isinstance(members, dict):
            continue
        out[str(team)] = {
            str(ep): [str(v) if v is not None else "" for v in info] if isinstance(info, list) else []
            for ep, info in members.items()
        }
    return out


def normalize_team_organization(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"parts": {}, "team_staff": []}
    parts = raw.get("parts") if isinstance(raw.get("parts"), dict) else {}
    staff = raw.get("team_staff") if isinstance(raw.get("team_staff"), list) else []

    def member(m: Any) -> dict[str, str]:
        if not isinstance(m, dict):
            return {}
        return {k: str(m[k]) for k in ("ep_id", "email", "name") if m.get(k)}

    return {
        "parts": {str(p): [member(m) for m in (lst or []) if isinstance(m, dict)] for p, lst in parts.items()},
        "team_staff": [member(m) for m in staff if isinstance(m, dict)],
    }


async def fetch_organization(force: bool = False) -> dict[str, dict[str, list[str]]]:
    return await _cached("org", lambda: _fetch_org(), force)


async def _fetch_org() -> dict[str, dict[str, list[str]]]:
    return normalize_organization(await _davis_get("/rps/organization"))


async def fetch_team_organization(team: str, force: bool = False) -> dict[str, Any]:
    async def load() -> dict[str, Any]:
        try:
            raw = await _davis_get(f"/mongodb/team_organizations/{quote(team, safe='')}")
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return {"parts": {}, "team_staff": []}
            raise
        return normalize_team_organization(raw)

    return await _cached(f"team:{team}", load, force)
