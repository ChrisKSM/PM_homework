"""
Initiative 워크벤치 — TVPLAT Initiative 생성.

- 필드는 허용 목록으로 걸러 서버에서 검증하고, project / issuetype / label 은 서버가 고정한다.
  assignee 는 Unassigned 로 생성한다 (Owner 는 생성된 Jira 페이지에서 지정).
- 사전 검증: TV Jira createmeta(PAT) 로 화면에 없는 필드 · 허용값 불일치 · Jira 필수 필드를 확인한다.
- 생성(AD, 선택): Davis InitiativePage 와 동일하게 davis-db-api `POST /jira/issue`
  (X-API-Key + X-Jira-Id / X-Jira-Password). davis key 가 없으면 TV Jira 에 Basic 인증으로 직접 생성.
- 생성(token, 기본): BE TVJIRA_API_TOKEN 으로 생성. INITIATIVE_CREATE_TOKEN_MODE=false 면 끈다.
비밀번호는 요청 처리 중에만 쓰고 저장 · 로그하지 않는다.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Literal

import httpx

from config import settings
from services.initiative_org_service import _runtime_var, davis_api_key, davis_base_url

PROJECT_KEY = "TVPLAT"
ISSUE_TYPE = "Initiative"
CREATED_LABEL = "Created_By_Davis"
SCOPE_OF_CHANGE_ALIAS = "scopeOfChange"
SCOPE_OF_CHANGE_NAMES = ("scope of change",)

_USER_FIELDS = {"customfield_35456"}
_OPTION_FIELDS = {
    "customfield_35455",  # Grouping
    "customfield_35516",  # Categorization
    "customfield_37099",  # Future Preparation
    "customfield_35541",  # SRS작성필요여부
    "customfield_35454",  # Estimated Effort
    "customfield_35540",  # Controllability Risk
    "customfield_37102",  # Platform Upgrade restrictions
    SCOPE_OF_CHANGE_ALIAS,
}
_MULTI_OPTION_FIELDS = {"customfield_36694", "customfield_36038", "customfield_36695"}
_LABEL_FIELDS = {"customfield_35517"}
_DATE_FIELDS = {"duedate", "customfield_35441"}
_TEXT_FIELDS = {"description", "customfield_37111", "customfield_37112", "customfield_37113"}
_CORE_FIELDS = {"project", "issuetype", "summary"}

ALLOWED_FIELDS = (
    {"summary", "components", "fixVersions", "labels"}
    | _USER_FIELDS
    | _OPTION_FIELDS
    | _MULTI_OPTION_FIELDS
    | _LABEL_FIELDS
    | _DATE_FIELDS
    | _TEXT_FIELDS
)

_JIRA_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MAX_TEXT = 32000
_MAX_NAME = 255
_META_TTL = 1800

_meta_cache: dict[str, tuple[float, Any]] = {}


class InitiativeInputError(ValueError):
    pass


class JiraCreateError(RuntimeError):
    def __init__(self, status: int, message: str, field_errors: dict[str, str] | None = None):
        super().__init__(message)
        self.status = status
        self.field_errors = field_errors or {}


# ── 입력 검증 ──────────────────────────────────────────────


def valid_jira_id(value: str) -> bool:
    return bool(_JIRA_ID_RE.match(value or ""))


def _name(v: Any, field: str) -> str:
    s = str(v or "").strip()
    if not s or len(s) > _MAX_NAME:
        raise InitiativeInputError(f"{field}: 값이 비었거나 너무 깁니다")
    return s


def _named_list(v: Any, field: str, key: str = "name") -> list[dict[str, str]]:
    if not isinstance(v, list) or not v:
        raise InitiativeInputError(f"{field}: 목록이어야 합니다")
    out = []
    for item in v[:50]:
        raw = item.get(key) if isinstance(item, dict) else item
        out.append({key: _name(raw, field)})
    return out


def _user(v: Any, field: str) -> dict[str, str]:
    raw = v.get("name") if isinstance(v, dict) else v
    name = _name(raw, field)
    if not valid_jira_id(name):
        raise InitiativeInputError(f"{field}: Jira ID 형식이 아닙니다")
    return {"name": name}


def sanitize_fields(raw: Any) -> tuple[dict[str, Any], list[str]]:
    """허용 목록 · 형식 검증. (fields, ignoredKeys) — project/issuetype/label/assignee(Unassigned) 는 서버 고정."""
    if not isinstance(raw, dict):
        raise InitiativeInputError("fields 는 객체여야 합니다")
    fields: dict[str, Any] = {}
    ignored: list[str] = []
    for key, value in raw.items():
        if key in ("project", "issuetype"):
            continue
        if key not in ALLOWED_FIELDS:
            ignored.append(str(key))
            continue
        if value is None or value == "" or value == []:
            continue
        if key == "summary":
            fields[key] = _name(value, key)
        elif key in _USER_FIELDS:
            users = value if isinstance(value, list) else [value]
            fields[key] = [_user(u, key) for u in users[:20]]
        elif key in ("components", "fixVersions"):
            fields[key] = _named_list(value, key)
        elif key in _OPTION_FIELDS:
            fields[key] = {"value": _name(value.get("value") if isinstance(value, dict) else value, key)}
        elif key in _MULTI_OPTION_FIELDS:
            fields[key] = _named_list(value, key, key="value")
        elif key in _LABEL_FIELDS or key == "labels":
            if not isinstance(value, list):
                raise InitiativeInputError(f"{key}: 목록이어야 합니다")
            labels = [_name(x, key) for x in value[:20]]
            if any(re.search(r"\s", x) for x in labels):
                raise InitiativeInputError(f"{key}: label 에 공백을 넣을 수 없습니다")
            fields[key] = labels
        elif key in _DATE_FIELDS:
            s = str(value).strip()
            if not _DATE_RE.match(s):
                raise InitiativeInputError(f"{key}: YYYY-MM-DD 형식이어야 합니다")
            fields[key] = s
        elif key in _TEXT_FIELDS:
            s = str(value)
            if len(s) > _MAX_TEXT:
                raise InitiativeInputError(f"{key}: {_MAX_TEXT}자를 넘습니다")
            fields[key] = s
    if "summary" not in fields:
        raise InitiativeInputError("summary 는 필수입니다")
    labels = [x for x in fields.get("labels", []) if x != CREATED_LABEL]
    fields["labels"] = [CREATED_LABEL, *labels]
    # 생략하면 Jira 기본 담당자 규칙(Component lead · Project lead)이 적용되므로 명시적으로 비운다
    fields["assignee"] = {"name": None}
    fields["project"] = {"key": PROJECT_KEY}
    fields["issuetype"] = {"name": ISSUE_TYPE}
    return fields, ignored


# ── createmeta (TV Jira PAT) ──────────────────────────────


def _tvjira_base() -> str:
    return settings.tvjira_base_url.rstrip("/")


def _tvjira_token() -> str:
    try:
        from tvjira_client import resolve_tvjira_token

        return resolve_tvjira_token()
    except Exception:  # noqa: BLE001
        return ""


def _normalize_meta_field(fid: str, f: dict) -> dict[str, Any]:
    allowed = []
    for av in f.get("allowedValues") or []:
        if isinstance(av, dict):
            label = av.get("value") or av.get("name")
            if label:
                allowed.append(str(label))
    schema = f.get("schema") or {}
    return {
        "id": fid,
        "name": str(f.get("name") or fid),
        "required": bool(f.get("required")),
        "hasDefault": bool(f.get("hasDefaultValue")),
        "allowed": allowed,
        "type": schema.get("custom") or schema.get("type") or "",
    }


async def _load_createmeta() -> dict[str, dict[str, Any]]:
    token = _tvjira_token()
    if not token:
        raise RuntimeError("TVJIRA_API_TOKEN 미설정 — createmeta 조회 불가")
    base = _tvjira_base()
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    async with httpx.AsyncClient(headers=headers, verify=settings.tvjira_verify_ssl, timeout=30.0) as client:
        # Jira 8.4+ / 9.x
        resp = await client.get(f"{base}/rest/api/2/issue/createmeta/{PROJECT_KEY}/issuetypes")
        if resp.status_code == 200:
            types = resp.json().get("values") or []
            it = next((t for t in types if str(t.get("name", "")).lower() == ISSUE_TYPE.lower()), None)
            if not it:
                raise RuntimeError(f"{PROJECT_KEY} 에 {ISSUE_TYPE} issuetype 이 없습니다")
            out: dict[str, dict[str, Any]] = {}
            start = 0
            while True:
                r = await client.get(
                    f"{base}/rest/api/2/issue/createmeta/{PROJECT_KEY}/issuetypes/{it['id']}",
                    params={"startAt": start, "maxResults": 100},
                )
                r.raise_for_status()
                data = r.json()
                values = data.get("values") or []
                for f in values:
                    fid = f.get("fieldId") or f.get("key")
                    if fid:
                        out[fid] = _normalize_meta_field(fid, f)
                if data.get("isLast", True) or not values:
                    break
                start += len(values)
            return out
        # Jira 7.x / 8.x 구 API
        r = await client.get(
            f"{base}/rest/api/2/issue/createmeta",
            params={"projectKeys": PROJECT_KEY, "issuetypeNames": ISSUE_TYPE, "expand": "projects.issuetypes.fields"},
        )
        r.raise_for_status()
        projects = r.json().get("projects") or []
        its = (projects[0].get("issuetypes") if projects else None) or []
        if not its:
            raise RuntimeError(f"{PROJECT_KEY} 에 {ISSUE_TYPE} issuetype 이 없습니다")
        return {fid: _normalize_meta_field(fid, f) for fid, f in (its[0].get("fields") or {}).items()}


async def get_createmeta(force: bool = False) -> dict[str, dict[str, Any]]:
    now = time.monotonic()
    hit = _meta_cache.get("meta")
    if hit and not force and hit[0] > now:
        return hit[1]
    meta = await _load_createmeta()
    _meta_cache["meta"] = (now + _META_TTL, meta)
    return meta


def _value_labels(value: Any) -> list[str]:
    items = value if isinstance(value, list) else [value]
    out = []
    for v in items:
        if isinstance(v, dict):
            label = v.get("value") or v.get("name")
            if label:
                out.append(str(label))
    return out


def resolve_scope_of_change(fields: dict[str, Any], meta: dict[str, dict[str, Any]] | None) -> str | None:
    """임시 키 scopeOfChange → createmeta 이름 매칭 field id. 못 찾으면 제거."""
    if SCOPE_OF_CHANGE_ALIAS not in fields:
        return None
    value = fields.pop(SCOPE_OF_CHANGE_ALIAS)
    if not meta:
        return None
    for fid, f in meta.items():
        if f["name"].strip().lower() in SCOPE_OF_CHANGE_NAMES:
            fields[fid] = value
            return fid
    return None


def check_against_meta(fields: dict[str, Any], meta: dict[str, dict[str, Any]]) -> dict[str, Any]:
    not_on_screen = sorted(k for k in fields if k not in _CORE_FIELDS and k not in meta)
    invalid: list[dict[str, Any]] = []
    for k, v in fields.items():
        f = meta.get(k)
        if not f or not f["allowed"] or k in ("components", "fixVersions", "labels"):
            continue
        bad = [x for x in _value_labels(v) if x not in f["allowed"]]
        if bad:
            invalid.append({"field": k, "name": f["name"], "values": bad, "allowed": f["allowed"][:50]})
    for k in ("components", "fixVersions"):
        f = meta.get(k)
        if f and f["allowed"] and k in fields:
            bad = [x for x in _value_labels(fields[k]) if x not in f["allowed"]]
            if bad:
                invalid.append({"field": k, "name": f["name"], "values": bad, "allowed": f["allowed"][:50]})
    required_missing = sorted(
        ({"field": fid, "name": f["name"]} for fid, f in meta.items()
         if f["required"] and not f["hasDefault"] and fid not in fields and fid not in ("reporter",)),
        key=lambda x: x["field"],
    )
    return {"notOnScreen": not_on_screen, "invalidValues": invalid, "requiredMissing": required_missing}


async def preflight(raw_fields: Any) -> dict[str, Any]:
    fields, ignored = sanitize_fields(raw_fields)
    meta_error = None
    try:
        meta = await get_createmeta()
    except Exception as e:  # noqa: BLE001
        meta, meta_error = None, _short_error(e)
    scope_field = resolve_scope_of_change(fields, meta)
    checks = check_against_meta(fields, meta) if meta else None
    return {
        "fields": fields,
        "ignoredKeys": ignored,
        "scopeOfChangeField": scope_field,
        "meta": {"available": meta is not None, "error": meta_error, "fieldCount": len(meta or {})},
        "checks": checks,
        "auth": auth_capabilities(),
    }


# ── 생성 ──────────────────────────────────────────────────


def token_mode_enabled() -> bool:
    return _runtime_var("INITIATIVE_CREATE_TOKEN_MODE").lower() not in ("0", "false", "no", "off")


def auth_capabilities() -> dict[str, Any]:
    return {
        "ad": True,
        "adVia": "davis-db-api" if davis_api_key() else "tvjira-basic",
        "token": token_mode_enabled() and bool(_tvjira_token()),
        "createmeta": bool(_tvjira_token()),
    }


def _short_error(e: Exception) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}"
    return f"{type(e).__name__}: {str(e)[:200]}"


def _parse_jira_error(resp: httpx.Response) -> tuple[str, dict[str, str]]:
    try:
        data = resp.json()
    except Exception:  # noqa: BLE001
        return (resp.text or "")[:500], {}
    inner = data.get("data") if isinstance(data, dict) and isinstance(data.get("data"), dict) else data
    candidates = [inner]
    detail = inner.get("detail") if isinstance(inner, dict) else None
    if isinstance(detail, dict):
        candidates.append(detail)
    elif isinstance(detail, str):
        m = re.search(r"\{.*\}", detail, re.S)
        if m:
            try:
                candidates.append(json.loads(m.group(0)))
            except Exception:  # noqa: BLE001
                pass
    errors: dict[str, str] = {}
    messages: list[str] = []
    for c in candidates:
        if not isinstance(c, dict):
            continue
        if isinstance(c.get("errors"), dict):
            errors.update({str(k): str(v) for k, v in c["errors"].items()})
        messages += [str(x) for x in (c.get("errorMessages") or [])]
    if not messages and isinstance(detail, str):
        messages.append(detail[:500])
    if not messages and isinstance(inner, dict) and inner.get("message"):
        messages.append(str(inner["message"])[:500])
    text = "; ".join(messages + [f"{k}: {v}" for k, v in errors.items()]) or f"HTTP {resp.status_code}"
    return text[:800], errors


async def _post_issue(fields: dict[str, Any], mode: str, jira_id: str, password: str) -> tuple[dict, str]:
    body = {"fields": fields}
    if mode == "token":
        token = _tvjira_token()
        if not token:
            raise JiraCreateError(503, "TVJIRA_API_TOKEN 미설정")
        url = f"{_tvjira_base()}/rest/api/2/issue"
        kwargs: dict[str, Any] = {"headers": {"Authorization": f"Bearer {token}"}}
        via = "tvjira-token"
    elif davis_api_key():
        url = f"{davis_base_url()}/jira/issue"
        kwargs = {
            "headers": {"X-API-Key": davis_api_key(), "X-Jira-Id": jira_id, "X-Jira-Password": password},
        }
        via = "davis-db-api"
    else:
        url = f"{_tvjira_base()}/rest/api/2/issue"
        kwargs = {"auth": (jira_id, password)}
        via = "tvjira-basic"
    verify = settings.tvjira_verify_ssl if via != "davis-db-api" else True
    async with httpx.AsyncClient(verify=verify, timeout=60.0) as client:
        resp = await client.post(url, json=body, headers={"Accept": "application/json", **kwargs.pop("headers", {})}, **kwargs)
    if resp.status_code >= 400:
        message, errors = _parse_jira_error(resp)
        status = resp.status_code
        if status in (401, 403):
            hint = {
                "tvjira-token": "TV Jira 토큰 인증 실패 — BE TVJIRA_API_TOKEN 확인",
                "davis-db-api": "davis-db-api 인증 실패 — VALID_API_KEY(X-API-Key) 또는 AD ID / 비밀번호 확인",
                "tvjira-basic": "TV Jira 인증 실패 — AD ID / 비밀번호 확인",
            }[via]
            message = f"{hint} (HTTP {status}): {message}"
        raise JiraCreateError(status, message, errors)
    data = resp.json()
    inner = data.get("data") if isinstance(data, dict) and isinstance(data.get("data"), dict) else data
    return inner, via


async def create_initiative(
    raw_fields: Any,
    mode: Literal["ad", "token"],
    jira_id: str,
    password: str,
    drop_invalid: bool = True,
) -> dict[str, Any]:
    if mode == "token":
        if not token_mode_enabled():
            raise InitiativeInputError("token 모드가 꺼져 있습니다 (INITIATIVE_CREATE_TOKEN_MODE=false)")
    else:
        if not valid_jira_id(jira_id):
            raise InitiativeInputError("AD ID 형식이 올바르지 않습니다")
        if not password or len(password) > 256:
            raise InitiativeInputError("비밀번호를 입력하세요")

    fields, ignored = sanitize_fields(raw_fields)
    dropped: list[dict[str, str]] = []
    warnings: list[str] = []
    try:
        meta = await get_createmeta()
    except Exception as e:  # noqa: BLE001
        meta = None
        warnings.append(f"createmeta 사전 검증 생략 ({_short_error(e)})")
    scope_field = resolve_scope_of_change(fields, meta)
    if SCOPE_OF_CHANGE_ALIAS in (raw_fields or {}) and not scope_field:
        dropped.append({"field": SCOPE_OF_CHANGE_ALIAS, "reason": "Scope of Change field id 를 찾지 못함"})
    if meta and drop_invalid:
        checks = check_against_meta(fields, meta)
        for k in checks["notOnScreen"]:
            fields.pop(k, None)
            dropped.append({"field": k, "reason": "생성 화면에 없는 필드"})
        for inv in checks["invalidValues"]:
            if inv["field"] in _CORE_FIELDS:
                continue
            fields.pop(inv["field"], None)
            dropped.append({"field": inv["field"], "reason": f"허용값 아님: {', '.join(inv['values'])}"})

    try:
        created, via = await _post_issue(fields, mode, jira_id, password)
    except JiraCreateError as e:
        retryable = {k: v for k, v in e.field_errors.items() if k not in _CORE_FIELDS and k in fields}
        if not (drop_invalid and e.status == 400 and retryable):
            raise
        for k, v in retryable.items():
            fields.pop(k, None)
            dropped.append({"field": k, "reason": f"Jira 거부: {v}"})
        created, via = await _post_issue(fields, mode, jira_id, password)

    key = str(created.get("key") or "")
    if not key:
        raise JiraCreateError(502, "Jira 응답에 issue key 가 없습니다")
    return {
        "key": key,
        "id": str(created.get("id") or ""),
        "url": f"{_tvjira_base()}/browse/{key}",
        "via": via,
        "droppedFields": dropped,
        "ignoredKeys": ignored,
        "warnings": warnings,
        "sentFields": sorted(fields.keys()),
    }
